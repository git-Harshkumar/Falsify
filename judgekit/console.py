"""Rendering a run as text. One renderer, two callers.

The terminal and the web API must show the same report - if the site invented
its own wording, the two would drift and the site would be the one people quote.
So the API replays the same events through this class and hands the text to the
browser next to the structured result.

    con = Console(print)
    result = engine.run_check(problem, solution, opts, on_event=con.on_event)
"""

from __future__ import annotations

from . import report as rpt


class Console:
    """Turn the engine's events into the report the CLI has always printed."""

    def __init__(self, say, problem_arg=None, solution_label=None):
        self.say = say
        self.problem_arg = problem_arg
        self.solution_label = solution_label
        self.lines = []

    # ------------------------------------------------------------------ api
    def on_event(self, event):
        kind = event["type"]
        live = event.get("_live", {})
        handler = getattr(self, "_on_" + kind, None)
        if handler is not None:
            handler(event, live)

    def _say(self, text=""):
        self.lines.append(text)
        self.say(text)

    # -------------------------------------------------------------- events
    def _on_start(self, event, live):
        self._problem = live.get("problem")
        self._solution = self.solution_label or live.get("solution", "")
        self._say(rpt.header(live["problem"], self._solution, live["kind"],
                             live.get("wrapper")))

    def _on_plan(self, event, live):
        from .search import Shape
        shapes = [Shape(s["name"], s["seeds"], s["why"]) for s in event["shapes"]]
        self._say(rpt.plan_block(shapes))

    def _on_search_start(self, event, live):
        self._say("running:")

    def _on_attempt(self, event, live):
        self._say(rpt.attempt_line(live["attempt"]))

    def _on_minimising(self, event, live):
        self._say("minimising...")

    def _on_minimise_step(self, event, live):
        self._say("  %d tokens -> %d tokens" % (event["before"], event["after"]))

    def _on_timing_start(self, event, live):
        self._say("timing: the same solution, alone, at large sizes...")

    def _on_timing(self, event, live):
        self._say(rpt.timing_block(live["timing"], self._problem))

    def _on_single(self, event, live):
        self._say("judging one input from %s" % event["path"])
        if event["status"] == "rejected":
            self._say("  rejected by the validator: %s" % event["reason"])
        elif event["status"] == "pass":
            self._say("  pass  (expected %s)" % " ".join(event["expected"].split()))
        else:
            self._say("  %s  expected %s, got %s"
                      % (rpt.kind_text(event["kind"]),
                         " ".join(event["expected"].split()),
                         " ".join(event.get("got", "").split()) or "(no output)"))

    def _on_result(self, event, live):
        result = live["result"]
        problem = live.get("problem")
        if result.verdict == "fail":
            self._say(rpt.fail_block(problem,
                                     self.problem_arg or rpt.short_path(problem.dir),
                                     live["failure"], live["final_text"],
                                     live["expected"], live["got"],
                                     live["explanation"], live.get("mini"),
                                     self._solution or live.get("solution", "")))
        elif result.verdict == "pass":
            self._say(rpt.pass_block(live["search"], result.tests_run))
        self._say(rpt.footer())

    # ------------------------------------------------------------- helpers
    def text(self):
        return "\n".join(self.lines)
