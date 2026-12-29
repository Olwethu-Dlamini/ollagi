from ollagi.watcher import GIB, Action, SessionState, Settings, Watcher, level
from ollagi.system import MIB

S = Settings(action="freeze", red_seconds=10, green_seconds=60)
PLENTY, SHORT, CRITICAL = 4 * GIB, int(1.2 * GIB), int(0.5 * GIB)


def sessions(*items):
    return [SessionState(name, mib * MIB, frozen) for name, mib, frozen in items]


def test_levels_from_free_memory_and_pressure():
    assert level(PLENTY, 0.0, S) == "green"
    assert level(SHORT, 0.0, S) == "amber"
    assert level(PLENTY, 15.0, S) == "amber"
    assert level(CRITICAL, 0.0, S) == "red"
    assert level(PLENTY, 45.0, S) == "red"


def test_red_must_last_before_anything_is_frozen():
    w = Watcher(S)
    two = sessions(("small", 400, False), ("big", 2000, False))
    assert w.step(0, CRITICAL, 0, two) == []
    assert w.step(9, CRITICAL, 0, two) == []
    assert w.step(10, CRITICAL, 0, two) == [Action("freeze", "big")]


def test_one_session_per_red_period_never_all_at_once():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("small", 400, False), ("big", 2000, False)))
    assert w.step(10, CRITICAL, 0, sessions(("small", 400, False), ("big", 2000, False))) == [Action("freeze", "big")]
    after = sessions(("small", 400, False), ("big", 2000, True))
    assert w.step(15, CRITICAL, 0, after) == []  # waits a full red period again
    assert w.step(20, CRITICAL, 0, after) == [Action("freeze", "small")]


def test_a_short_spike_does_nothing():
    w = Watcher(S)
    one = sessions(("big", 2000, False))
    w.step(0, CRITICAL, 0, one)
    w.step(5, PLENTY, 0, one)  # back to green before 10 s
    assert w.step(12, CRITICAL, 0, one) == []  # red restarted at 12, not 0


def test_green_for_long_enough_thaws_one_frozen_session_at_a_time():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("a", 900, False), ("b", 800, False)))
    w.step(10, CRITICAL, 0, sessions(("a", 900, False), ("b", 800, False)))  # freezes a
    w.step(20, CRITICAL, 0, sessions(("a", 900, True), ("b", 800, False)))  # freezes b
    frozen = sessions(("a", 900, True), ("b", 800, True))
    w.step(21, PLENTY, 0, frozen)  # green starts
    assert w.step(80, PLENTY, 0, frozen) == []
    assert w.step(81, PLENTY, 0, frozen) == [Action("thaw", "a")]  # frozen first, thawed first
    assert w.step(100, PLENTY, 0, sessions(("a", 900, False), ("b", 800, True))) == []
    assert w.step(141, PLENTY, 0, sessions(("a", 900, False), ("b", 800, True))) == [Action("thaw", "b")]


def test_a_freeze_that_frees_nothing_ends_in_a_stop():
    # The frozen session is what holds the memory (a game, a runaway build): freezing stops the
    # growth but frees nothing, so the machine can never turn green and thaw it.
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("game", 9800, False)))
    assert w.step(10, CRITICAL, 0, sessions(("game", 9800, False))) == [Action("freeze", "game")]
    frozen = sessions(("game", 9800, True))
    assert [a for t in range(12, 70, 2) for a in w.step(t, CRITICAL, 0, frozen)] == []
    assert w.step(70, CRITICAL, 0, frozen) == [Action("stop", "game")]  # 60 s red after the freeze
    assert [a for t in range(72, 600, 2) for a in w.step(t, PLENTY, 0, [])] == []  # gone: no thaw


def test_a_freeze_that_eases_memory_is_never_turned_into_a_stop():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("build", 2000, False)))
    w.step(10, CRITICAL, 0, sessions(("build", 2000, False)))  # freezes build
    frozen = sessions(("build", 2000, True))
    assert [a for t in range(12, 600, 2) for a in w.step(t, SHORT, 0, frozen)] == []  # amber, not red


def test_a_freeze_that_worked_is_not_blamed_for_a_later_red():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("a", 900, False), ("b", 400, False)))
    w.step(10, CRITICAL, 0, sessions(("a", 900, False), ("b", 400, False)))  # freezes a
    later = sessions(("a", 900, True), ("b", 400, False))
    for t in range(12, 100, 2):
        w.step(t, SHORT, 0, later)  # amber: the freeze helped
    w.step(100, CRITICAL, 0, later)  # b grows: red again
    assert w.step(110, CRITICAL, 0, later) == [Action("freeze", "b")]  # not a stop of a
    both = sessions(("a", 900, True), ("b", 400, True))
    assert [a for t in range(112, 170, 2) for a in w.step(t, CRITICAL, 0, both)] == []
    assert w.step(170, CRITICAL, 0, both) == [Action("stop", "b")]  # b's freeze freed nothing
    only_a = sessions(("a", 900, True))
    assert [a for t in range(172, 180, 2) for a in w.step(t, CRITICAL, 0, only_a)] == []
    assert w.step(180, CRITICAL, 0, only_a) == [Action("stop", "a")]  # still red and nothing else left


def test_a_stop_that_fails_is_tried_again_after_a_red_period():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("game", 9800, False)))
    w.step(10, CRITICAL, 0, sessions(("game", 9800, False)))  # freezes game
    frozen = sessions(("game", 9800, True))
    assert w.step(70, CRITICAL, 0, frozen) == [Action("stop", "game")]
    assert w.step(78, CRITICAL, 0, frozen) == []  # the stop failed: still there, still frozen
    assert w.step(80, CRITICAL, 0, frozen) == [Action("stop", "game")]


def test_two_stuck_freezes_are_stopped_one_red_period_apart_oldest_first():
    w = Watcher(S)
    w.step(0, CRITICAL, 0, sessions(("a", 900, False), ("b", 800, False)))
    w.step(10, CRITICAL, 0, sessions(("a", 900, False), ("b", 800, False)))  # freezes a
    w.step(20, CRITICAL, 0, sessions(("a", 900, True), ("b", 800, False)))  # freezes b
    both = sessions(("a", 900, True), ("b", 800, True))
    assert [a for t in range(22, 70, 2) for a in w.step(t, CRITICAL, 0, both)] == []
    assert w.step(70, CRITICAL, 0, both) == [Action("stop", "a")]
    only_b = sessions(("b", 800, True))
    assert [a for t in range(72, 80, 2) for a in w.step(t, CRITICAL, 0, only_b)] == []
    assert w.step(80, CRITICAL, 0, only_b) == [Action("stop", "b")]


def test_sessions_frozen_by_hand_are_never_thawed_by_the_watcher():
    w = Watcher(S)
    w.step(0, PLENTY, 0, [])
    assert w.step(500, PLENTY, 0, sessions(("mine", 900, True))) == []


def test_warn_mode_only_writes_an_event_once():
    w = Watcher(Settings(action="warn", red_seconds=10))
    one = sessions(("big", 2000, False))
    w.step(0, CRITICAL, 0, one)
    assert w.step(10, CRITICAL, 0, one) == []
    assert w.step(20, CRITICAL, 0, one) == []
    assert sum("warn only" in e.text for e in w.events) == 1


def test_stop_mode_stops_the_heaviest():
    w = Watcher(Settings(action="stop", red_seconds=10))
    two = sessions(("small", 400, False), ("big", 2000, False))
    w.step(0, CRITICAL, 0, two)
    assert w.step(10, CRITICAL, 0, two) == [Action("stop", "big")]
