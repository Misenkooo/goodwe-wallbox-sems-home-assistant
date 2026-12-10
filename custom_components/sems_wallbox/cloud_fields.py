"""Allowlisted SEMS+ reports, independent of controls and transport defaults.

Unknown codes remain codes. No value in this module authorizes a device write.
Only scalar, explicitly named fields can reach entities or diagnostics.
"""

import math
import time
from datetime import datetime

INFORMATION_FIELDS = ("updateTime", "workStu", "modelType", "safetyFirm", "charGunNum", "isHems", "addTime")


def information_fields(serial, rows):
    """Keep the cloud's report timestamp after checking device identity."""
    if not isinstance(rows, list):
        return {}
    values = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("code"), str):
            return {}
        if row["code"] in values:
            return {}
        values[row["code"]] = row.get("data")
    if values.get("sn") != serial or values.get("deviceType") != "ev_charger":
        return {}
    result = reported_fields(values, INFORMATION_FIELDS)
    stamp = result.get("updateTime")
    try:
        if not isinstance(stamp, str) or not (" " in stamp or "T" in stamp):
            raise ValueError
        datetime.fromisoformat(stamp)
    except ValueError:
        result.pop("updateTime", None)
    return result

DEVICE_FIELDS = (
    "chargingPower", "proCharToday", "proCharTotal", "mileage", "mileageUnit",
    "status", "faultStatus", "onlineStatus", "runningStatus", "isHems",
    "pileGeneration",
)
DETAIL_FIELDS = (
    "chargeMaxPower", "chargedNow", "currentLimit", "dynamicLoad",
    "ensureMinimumChargingPower", "finishTime", "lockChargingPlug", "maxEnergy",
    "minEnergy", "phaseSwitch", "ratedMaxiChargePower", "soc",
    "scheduleChargeMaxPower", "scheduleFinishTime", "scheduleMaxEnergy",
    "scheduleMinEnergy", "scheduleSOC", "chargeFromGrid", "chargeMode",
    "scheduleChargeMode", "scheduleMode", "scheduleTime", "scheduleTotalMinute",
    "status", "workState", "startStatus", "unit", "mileage", "invConnStu",
    "vehConnStu", "emsConnStu", "gwMeterConnStu", "midMeterConnStu",
    "buyPwrLimit", "singleThreePhaseSwitch", "alwaysCharge",
    "gridControlLimitValue", "gridControlLimitSwitch", "safetyFirm",
)
SESSION_FIELDS = (
    "chargeStartTime", "chargeEndTime", "currentChargeQuantity", "chargeTimeLength",
    "mileage", "unit", "charGun", "averCharP", "maxCharP", "status",
    "overViewStatus", "workStu", "setDIEnableSwatch", "diEnablePower",
    "maxPowerLimit", "buyPwrLimit", "pevChar",
)


def reported_fields(values, fields):
    """Retain reported scalar values, including zero/false, without identifiers."""
    if not isinstance(values, dict):
        return {}
    result = {}
    for key in fields:
        value = values.get(key)
        if value is None or isinstance(value, (dict, list, tuple)):
            continue
        if isinstance(value, str) and len(value) <= 128:
            result[key] = value
        elif type(value) in (bool, int, float) and math.isfinite(value):
            result[key] = value
    return result


def nonnegative_number(value):
    """An absent/invalid report is unknown, never a fabricated zero."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


class CloudDeviceReportPoller:
    """Bound optional device-list reads independently of fast telemetry polling."""

    fields = DEVICE_FIELDS
    api_method = "fetch_cloud_device_report"

    def __init__(self, interval=60, clock=time.monotonic):
        self.interval = interval
        self.clock = clock
        self.next_read = 0
        self.report = {}

    async def async_read(self, hass, api, serial):
        """Cache a successful response for one minute; clear it on a failed read.

        Requests use the existing serialized API session and rate-limit gate.
        The coordinator handles optional-read failures; no extra login is made.
        """
        if self.clock() >= self.next_read:
            self.next_read = self.clock() + self.interval
            self.report = {}
            report = await hass.async_add_executor_job(getattr(api, self.api_method), serial)
            self.report = reported_fields(report, self.fields)
        return dict(self.report)


class CloudInformationReportPoller(CloudDeviceReportPoller):
    """Cache the separate device-information source, including its updateTime."""

    fields = INFORMATION_FIELDS
    api_method = "fetch_cloud_information_report"
