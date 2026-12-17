"""Syringe — serial-rotating emulator farm for Google Play's 12-tester / 14-day
closed-testing production-access requirement.

Twelve Google accounts live on twelve headless Android emulators. A rotation
worker boots one tester at a time (~20 min slots), drives a humanized session
in the app under test, kills the emulator, and moves to the next tester whose
wake moment has come. A sqlite tracker watches the 14-day streaks.
"""

__version__ = "0.1.0"