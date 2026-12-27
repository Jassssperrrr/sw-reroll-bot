"""Runs the steps of a script: numbering, logging, jumping, and protecting a finished account."""
import logging
import time

from game import JumpTo, StopBot

log = logging.getLogger("reroll")


class Runner:
    def __init__(self, bot, script, discard_won=False):
        """script: {section name: [steps]}.
        discard_won: allow resetting an account that reached the goal."""
        self.bot = bot
        self.discard_won = discard_won
        self.steps = []                # (section, step); the index is the step number
        self.sections = {}             # section -> (first step number, number after its last step)
        for section, steps in script.items():
            first = len(self.steps)
            self.steps += [(section, step) for step in steps]
            self.sections[section] = (first, len(self.steps))
        bot.step_count = len(self.steps)

    def find(self, name):
        """The step number of a section's first step, or of a step number itself."""
        if name in self.sections:
            return self.sections[name][0]
        if name.isdigit() and int(name) < len(self.steps):
            return int(name)
        raise ValueError(f"Unknown section {name!r}. Use a step number up to {len(self.steps) - 1}, "
                         f"or one of: {', '.join(self.sections)}")

    def check_won(self, number):
        """Stop before any reset step while the account is one that reached the goal."""
        if self.steps[number][0] == "reset" and not self.discard_won:
            won = self.bot.state.won_account()
            if won:
                raise StopBot(f"this account reached the goal ({won}). Save it first; "
                              "to reset it anyway, add --discard-won")

    def run(self, first=0):
        """Run the steps from `first` on, logging each step with its number and section."""
        number, section, section_start = first, None, 0.0
        while number < len(self.steps):
            step_section, step = self.steps[number]
            if step_section != section:
                self._log_done(section, section_start)
                section, section_start = step_section, time.time()
                log.info(f"== section {section} (step {number})")
            self.check_won(number)
            log.info(f"[{number}] {step}")
            try:
                step.run(self.bot)
            except JumpTo as jump:
                number = self.find(str(jump.target))
                log.info(f"  jumping to step {number}")
                continue
            number += 1
        self._log_done(section, section_start)

    @staticmethod
    def _log_done(section, start):
        if section:
            log.info(f"== {section} done in {time.time() - start:.0f}s")
