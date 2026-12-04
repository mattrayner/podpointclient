from .helpers.enums import StringEnum

class ChargeMode(StringEnum):
    """An ENUM representing the current charge mode"""
    MANUAL   = "Manual"
    SMART    = "Smart"
    OVERRIDE = "Override"