"""Captured SEMS+ counters, optional polling and report privacy regressions."""

import importlib
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

PACKAGE = "sems_cloud_fields_tests"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(Path(__file__).parents[1] / "custom_components/sems_wallbox")]
sys.modules[PACKAGE] = package
const = types.ModuleType(PACKAGE + ".const")
const.DOMAIN = "sems_wallbox"
sys.modules[const.__name__] = const
fields = importlib.import_module(PACKAGE + ".cloud_fields")
sensors = importlib.import_module(PACKAGE + ".cloud_sensors")
api_module = importlib.import_module(PACKAGE + ".sems_api")


def owner(**groups):
    return SimpleNamespace(data={"TEST": groups}, last_update_success=True)


def by_key(coordinator, key):
    return next(e for e in sensors.cloud_sensors(coordinator, "TEST")
                if e._attr_unique_id == "TEST_" + key)


def test_distinct_counter_sources_and_existing_history_identity():
    coordinator = owner(_cloud_device={"proCharTotal":"7.09", "proCharToday":"7.09"},
                        _cloud_session={"currentChargeQuantity":5.84}, last_charge_energy=5.84)
    total = by_key(coordinator, "cloud_total_energy")
    daily = by_key(coordinator, "cloud_daily_energy")
    assert total.native_value == daily.native_value == 7.09
    assert total._attr_state_class == "total_increasing"
    assert total._attr_device_class == "energy"
    assert total._attr_native_unit_of_measurement == "kWh"
    assert not any(e._attr_unique_id == "TEST-energy" for e in sensors.cloud_sensors(coordinator, "TEST"))
    # Daily rollover must not reset or replace the lifetime meter.
    coordinator.data["TEST"]["_cloud_device"]["proCharToday"] = "0"
    assert daily.native_value == 0 and daily.available
    assert total.native_value == 7.09


@pytest.mark.parametrize("value", [None, "", "bad", "NaN", "inf", float("inf"), -1, True, False])
def test_bad_energy_report_is_unknown_not_zero(value):
    entity = by_key(owner(_cloud_device={"proCharTotal":value}), "cloud_total_energy")
    assert entity.native_value is None
    assert not entity.available


def test_optional_source_failure_does_not_fall_back_to_session_energy():
    coordinator = owner(last_charge_energy=5.84)
    entity = by_key(coordinator, "cloud_total_energy")
    assert entity.native_value is None and not entity.available
    coordinator.data["TEST"]["_cloud_device"] = {"proCharTotal":"7.09"}
    coordinator.last_update_success = False
    assert not entity.available


def test_reports_retain_unknown_codes_and_false_but_drop_identity_and_credentials():
    raw = {"onlineStatus":False, "status":8, "proCharToday":0, "sn":"private-sn",
           "stationId":"private-plant", "token":"private-token", "email":"private-email",
           "mileage":{"password":"private-password"}, "chargingPower":float("nan")}
    report = fields.reported_fields(raw, fields.DEVICE_FIELDS)
    assert report == {"proCharToday":0,"status":8,"onlineStatus":False}
    assert "private" not in json.dumps(report)
    entity = by_key(owner(_cloud_device=report), "cloud_device")
    assert entity.extra_state_attributes == report
    assert entity._attr_entity_category == "diagnostic"


def test_session_and_firmware_entities_preserve_actual_cloud_fields():
    coordinator = owner(_cloud_session={"chargeStartTime":"2026-12-10 18:03:18",
        "chargeEndTime":"2026-12-10 19:34:46", "averCharP":4.0065, "maxCharP":11.1,
        "mileage":29.2,"unit":"km"}, _cloud_detail={"safetyFirm":"1.0.13"})
    assert by_key(coordinator,"last_session_start").native_value == "2026-12-10 18:03:18"
    assert by_key(coordinator,"last_session_start")._attr_device_class is None
    assert by_key(coordinator,"last_session_peak_power").native_value == 11.1
    assert by_key(coordinator,"cloud_firmware").native_value == "1.0.13"
    distance = by_key(coordinator,"last_session_estimated_distance")
    assert distance.native_value == 29.2 and distance.native_unit_of_measurement == "km"
    coordinator.data["TEST"]["_cloud_session"]["unit"] = "unknown-code"
    assert distance.native_value is None and not distance.available


async def test_device_list_reads_are_bounded_and_clear_stale_counters_on_error():
    now = [0]
    poller = fields.CloudDeviceReportPoller(clock=lambda: now[0])
    api = SimpleNamespace(fetch_cloud_device_report=Mock(return_value={"proCharTotal":"7.09"}))
    async def executor(function, *args):
        return function(*args)
    hass = SimpleNamespace(async_add_executor_job=executor)
    assert (await poller.async_read(hass,api,"TEST"))["proCharTotal"] == "7.09"
    for now[0] in range(5,60,5):
        assert await poller.async_read(hass,api,"TEST")
    assert api.fetch_cloud_device_report.call_count == 1
    now[0] = 60
    api.fetch_cloud_device_report.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        await poller.async_read(hass,api,"TEST")
    assert poller.report == {}
    now[0] = 65
    assert await poller.async_read(hass,api,"TEST") == {}
    assert api.fetch_cloud_device_report.call_count == 2
    now[0] = 120
    api.fetch_cloud_device_report.side_effect = None
    api.fetch_cloud_device_report.return_value = {"proCharTotal":"8.00"}
    assert (await poller.async_read(hass,api,"TEST"))["proCharTotal"] == "8.00"


@pytest.mark.parametrize("rows,expected", [
    ([{"sn":"TEST","stationId":"PLANT","deviceType":"EV_CHARGER","proCharTotal":"7.09"}], {"proCharTotal":"7.09"}),
    ([{"sn":"OTHER","stationId":"PLANT","deviceType":"EV_CHARGER","proCharTotal":"99"}], {}),
    ([{"sn":"TEST","stationId":"OTHER","deviceType":"EV_CHARGER","proCharTotal":"99"}], {}),
    ([{"sn":"TEST","stationId":"PLANT","deviceType":"INVERTER","proCharTotal":"99"}], {}),
    ([{"sn":"TEST","stationId":"PLANT","deviceType":"EV_CHARGER"}]*2, {}),
])
def test_device_report_matches_one_charger_and_plant(rows, expected):
    api = api_module.SemsApi(Mock(),"test@example.invalid","not-a-real-password")
    api._plant_id = "PLANT"
    api.fetch_ev_chargers = Mock(return_value=rows)
    assert api.fetch_cloud_device_report("TEST") == expected
    api.fetch_ev_chargers.assert_called_once_with("PLANT")


def test_api_keeps_raw_detail_and_session_without_exposing_identity():
    api = api_module.SemsApi(Mock(),"test@example.invalid","not-a-real-password")
    api._plant_id = "PLANT"
    api._web_token = {"uid":"test","token":"test","timestamp":0}
    api._product_model = "GW11K-HCA-20"
    def response(data):
        result = Mock(status_code=200)
        result.json.return_value = {"code":"00000","data":data}
        return result
    with patch("requests.post",return_value=response({"safetyFirm":"1.0.13","invConnStu":1,
                "gridControlLimitSwitch":0,"password":"private-password"})):
        detail = api.get_data_gen2("TEST")
    assert detail["fireware"] == "1.0.13"
    assert detail["_cloud_detail"] == {"invConnStu":1,"gridControlLimitSwitch":0,"safetyFirm":"1.0.13"}
    with patch("requests.get",return_value=response({"chargeLog":{"chargePileSN":"TEST",
                "currentChargeQuantity":5.84,"workStu":8,"maxCharP":11.1}})):
        session = api.fetch_last_charge("TEST")
    assert session["last_charge_energy"] == 5.84
    assert session["_cloud_session"] == {"currentChargeQuantity":5.84,"maxCharP":11.1,"workStu":8}


@pytest.mark.parametrize("stamp", ["2026-12-11 00:21:35", "2026-12-11T00:21:35+01:00", None, "invalid", "2026-12-11"])
def test_information_timestamp_is_device_report_not_request_time(stamp):
    rows = [{"code":code,"data":data} for code,data in {
        "sn":"TEST", "deviceType":"ev_charger", "updateTime":stamp, "addTime":"2026-12-10 17:46:08"}.items()]
    result = fields.information_fields("TEST",rows)
    valid = stamp is not None and (" " in stamp or "T" in stamp)
    assert result.get("updateTime") == (stamp if valid else None)
    assert fields.information_fields("OTHER",rows) == {}
    assert fields.information_fields("TEST",rows+rows) == {}
    entity = by_key(owner(_cloud_information=result),"cloud_data_updated")
    assert entity.native_value == (stamp if valid else None)
    assert entity.available == valid
    assert entity.extra_state_attributes["source_field"] == "updateTime"
