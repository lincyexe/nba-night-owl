"""French date labels shared by the terminal output and the web page."""

from night_owl.sleep import WEEKDAYS

SHORT_WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def long_date(day):
    """Return "mercredi 20/01/2027"."""
    return f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}"


def short_start(moment):
    """Return "jeu. 21/01 01:30" for a Paris datetime."""
    return f"{SHORT_WEEKDAYS[moment.weekday()]} {moment:%d/%m %H:%M}"
