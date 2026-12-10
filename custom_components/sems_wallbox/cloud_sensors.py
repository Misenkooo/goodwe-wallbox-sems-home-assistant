"""Read-only entities for separately sourced SEMS+ energy and raw reports."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .cloud_fields import nonnegative_number


class SemsCloudFieldSensor(CoordinatorEntity, SensorEntity):
    """Read one field without confusing session, daily and lifetime counters."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator, serial, group, field, key, name, *,
                 device_class=None, unit=None, state_class=None, diagnostic=False):
        super().__init__(coordinator)
        self.serial = serial
        self.group = group
        self.field = field
        self._attr_unique_id = f"{serial}_{key}"
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = state_class
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        value = (self.coordinator.data.get(self.serial, {}).get(self.group) or {}).get(self.field)
        if self._attr_native_unit_of_measurement is not None:
            return nonnegative_number(value)
        return value

    @property
    def available(self):
        return self.coordinator.last_update_success and self.native_value is not None

    @property
    def extra_state_attributes(self):
        return {"source": self.group.removeprefix("_cloud_"), "source_field": self.field}

    @property
    def device_info(self):
        data = self.coordinator.data.get(self.serial, {})
        return {"identifiers": {(DOMAIN, self.serial)}, "name": data.get("name") or f"GoodWe Wallbox {self.serial}",
                "manufacturer": "GoodWe", "model": data.get("model", "unknown"),
                "sw_version": data.get("fireware") or "unknown"}


class SemsCloudReportSensor(SemsCloudFieldSensor):
    """Keep uninterpreted settings/codes visible without inventing their meaning."""

    _attr_icon = "mdi:code-json"

    def __init__(self, coordinator, serial, group, name):
        super().__init__(coordinator, serial, group, "", group.removeprefix("_"), name, diagnostic=True)

    @property
    def native_value(self):
        return "reported" if self.coordinator.data.get(self.serial, {}).get(self.group) else None

    @property
    def extra_state_attributes(self):
        return dict(self.coordinator.data.get(self.serial, {}).get(self.group) or {})


class SemsCloudDistanceSensor(SemsCloudFieldSensor):
    """An estimated range, with only the unit explicitly reported by SEMS+."""

    _attr_icon = "mdi:map-marker-distance"

    @property
    def native_unit_of_measurement(self):
        unit = (self.coordinator.data.get(self.serial, {}).get(self.group) or {}).get(self.unit_field)
        return unit if unit in ("km", "mi") else None

    @property
    def native_value(self):
        if self.native_unit_of_measurement is None:
            return None
        return nonnegative_number((self.coordinator.data.get(self.serial, {}).get(self.group) or {}).get(self.field))


def cloud_sensors(coordinator, serial):
    """Use new identities; leave existing session-energy history untouched."""
    entities = []
    for field, key, name in (
        ("proCharTotal", "cloud_total_energy", "Cloud total charged energy"),
        ("proCharToday", "cloud_daily_energy", "Cloud daily charged energy"),
    ):
        entities.append(SemsCloudFieldSensor(coordinator, serial, "_cloud_device", field, key, name,
            device_class=SensorDeviceClass.ENERGY, unit=UnitOfEnergy.KILO_WATT_HOUR,
            state_class=SensorStateClass.TOTAL_INCREASING))
    for field, key, name in (
        ("averCharP", "last_session_average_power", "Last session average power"),
        ("maxCharP", "last_session_peak_power", "Last session peak power"),
    ):
        entities.append(SemsCloudFieldSensor(coordinator, serial, "_cloud_session", field, key, name,
            device_class=SensorDeviceClass.POWER, unit=UnitOfPower.KILO_WATT))
    # The cloud timestamps carry no UTC offset. Preserve the reported local
    # strings rather than guessing a timezone for HA timestamp entities.
    for field, key, name in (
        ("chargeStartTime", "last_session_start", "Last session start (cloud local time)"),
        ("chargeEndTime", "last_session_end", "Last session end (cloud local time)"),
    ):
        entities.append(SemsCloudFieldSensor(coordinator, serial, "_cloud_session", field, key, name))
    entities.append(SemsCloudFieldSensor(coordinator, serial, "_cloud_detail", "safetyFirm",
        "cloud_firmware", "Cloud firmware", diagnostic=True))
    entities.append(SemsCloudFieldSensor(coordinator, serial, "_cloud_information", "updateTime",
        "cloud_data_updated", "Cloud data updated (cloud local time)", diagnostic=True))
    for group, unit_field, key, name in (
        ("_cloud_device", "mileageUnit", "cloud_estimated_distance", "Cloud estimated charged range"),
        ("_cloud_session", "unit", "last_session_estimated_distance", "Last session estimated range"),
    ):
        entity = SemsCloudDistanceSensor(coordinator, serial, group, "mileage", key, name)
        entity.unit_field = unit_field
        entities.append(entity)
    for group, name in (("_cloud_device", "Cloud device report"),
                        ("_cloud_detail", "Cloud configuration report"),
                        ("_cloud_session", "Cloud last session report"),
                        ("_cloud_information", "Cloud device information report")):
        entities.append(SemsCloudReportSensor(coordinator, serial, group, name))
    return entities
