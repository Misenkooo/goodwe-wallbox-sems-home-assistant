# SEMS+ cloud fields and separate energy counters

This change adds read-only cloud observations. It does not add device commands
or change the identity/history of the existing session-energy entity.

The sample was captured on an EU SEMS+ generation-2 GW11K-HCA-20
(GW11K-HCA-G2, firmware 1.0.13) while idle. It is not a claim that every model
or cloud response includes these fields.

## Entities added

| Source | Field | Entity | Statistics/semantics |
|---|---|---|---|
| Device List | `proCharTotal` | Cloud total charged energy | kWh, energy, total_increasing; intended for HA Energy |
| Device List | `proCharToday` | Cloud daily charged energy | kWh, energy, total_increasing; daily rollover |
| Last charge | `averCharP` | Last session average power | kW; describes a session, not instantaneous power |
| Last charge | `maxCharP` | Last session peak power | kW; describes a session |
| Last charge | `chargeStartTime` | Last session start (cloud local time) | Original string; no timezone is invented |
| Last charge | `chargeEndTime` | Last session end (cloud local time) | Original string |
| Device List | `mileage`, `mileageUnit` | Cloud estimated charged range | Only reported km/mi; not vehicle odometer/range telemetry |
| Last charge | `mileage`, `unit` | Last session estimated range | Only reported km/mi |
| Detail | `safetyFirm` | Cloud firmware | Also populates existing device firmware metadata |
| Equipment information | `updateTime` | Cloud data updated (cloud local time) | Device report time returned by SEMS, never HA request time |
| Device List | Allowlisted fields below | Cloud device report | Read-only diagnostic attributes |
| Detail | Allowlisted fields below | Cloud configuration report | Read-only diagnostic attributes |
| Last charge | Allowlisted fields below | Cloud last session report | Read-only diagnostic attributes |
| Equipment information | Allowlisted fields below | Cloud device information report | Read-only diagnostic attributes |

The four report sensors and integration diagnostics preserve uninterpreted
codes without claiming they are booleans, connection states or write targets.

### Why a different total counter is needed

An observed Device List response contained `proCharTotal: "7.09"` and
`proCharToday: "7.09"`, matching the SEMS+ Total Charged/Daily Charged columns.
The last-session endpoint simultaneously returned
`currentChargeQuantity: 5.84`. The latter remains session energy.

The new counters have distinct unique IDs (`<sn>_cloud_total_energy` and
`<sn>_cloud_daily_energy`). The existing `<sn>-energy` is unchanged. No
historical energy is backfilled and the counters are not added to each other.
The first lifetime reading establishes a statistics baseline. Long-term
cloud counter behavior across sessions/days should be checked on more devices.

Device List reads reuse the existing authenticated/serialized API and request
gate. They run at most once per 60 seconds, even with faster telemetry polling.
A failed optional read clears its report and does not invalidate successfully
read configuration or session data. Missing/invalid counters are unavailable,
not zero; a real reported zero remains valid. The configured serial, station
and device type must match exactly one device-list row.

## All allowlisted fields

### Device List / EV Charger

`POST /sems-plant/api/web/device/centralized/page`, scoped to the configured
station, with `deviceTypeList: ["EV_CHARGER"]`.
Values are taken from `data.dataList[].children[]`.

| Fields | Treatment |
|---|---|
| `proCharTotal`, `proCharToday` | New energy sensors and diagnostic attributes |
| `mileage`, `mileageUnit` | New estimated-range sensor and raw attributes |
| `chargingPower` | Raw attribute; existing measured-power source remains unchanged |
| `status`, `faultStatus`, `onlineStatus`, `runningStatus` | Raw attributes; meanings not inferred |
| `isHems`, `pileGeneration` | Raw capability/generation attributes |

In this sample the UI displayed Idle while `onlineStatus` and `runningStatus`
were false. These fields must not directly replace verified connectivity or
charging observations without additional evidence.

Other captured Device List keys were `sn`, `stationId`, `stationName`, `name`,
`deviceType`, `model`, `orgName`, `orgId`, `addTime`, `zoneId`, `timespan`,
`picture`, `snQuery`. Identity/discovery fields retain their existing purpose.
Organization identifiers, pictures and administrative metadata are not copied
to the new diagnostic reports. `addTime` is not a device report timestamp.

### Configuration detail

| Fields | Treatment |
|---|---|
| `chargeMaxPower`, `currentLimit`, `dynamicLoad`, `ensureMinimumChargingPower`, `phaseSwitch`, `chargedNow` | Existing controls retained; reported values also preserved |
| `maxEnergy`, `minEnergy`, `soc`, `finishTime` | Existing mode-dependent targets retained; raw values preserved |
| `ratedMaxiChargePower`, `chargeMode`, `chargeFromGrid`, `scheduleMode`, `scheduleTotalMinute`, `status`, `workState`, `startStatus` | Existing mappings retained; raw values preserved |
| `vehConnStu` | Existing upstream vehicle-state handling retained; raw code preserved |
| `safetyFirm` | New firmware sensor and device metadata |
| `invConnStu`, `emsConnStu`, `gwMeterConnStu`, `midMeterConnStu` | Raw connection codes, not guessed on/off sensors |
| `buyPwrLimit`, `singleThreePhaseSwitch`, `alwaysCharge`, `gridControlLimitValue`, `gridControlLimitSwitch`, `lockChargingPlug` | Raw reported settings; no new writes |
| `scheduleChargeMaxPower`, `scheduleFinishTime`, `scheduleMaxEnergy`, `scheduleMinEnergy`, `scheduleSOC`, `scheduleChargeMode`, `scheduleTime` | Raw reservation settings, distinct from current-mode targets |
| `unit`, `mileage` | Raw estimated-range configuration |

All 39 keys present in the captured detail response are covered. Numeric
codes such as 170 are preserved exactly, rather than automatically reusing
their meaning from another setting.

### Last session: getLastCharge.chargeLog

| Fields | Treatment |
|---|---|
| `currentChargeQuantity`, `chargeTimeLength`, `workStu` | Existing energy/duration/state mappings retained |
| `pevChar` | Existing live-power mapping retained when reported; absent in the idle sample |
| `chargeStartTime`, `chargeEndTime`, `averCharP`, `maxCharP`, `mileage`, `unit` | New session entities plus raw attributes |
| `charGun`, `status`, `overViewStatus`, `setDIEnableSwatch`, `diEnablePower`, `maxPowerLimit`, `buyPwrLimit` | Raw session codes/settings; no new write semantics |

The identifying `chargePileSN` is still checked by the existing API method,
but is omitted from these diagnostic attributes. Session start/end strings
have no UTC offset. They intentionally are not HA timestamp-class entities.
Session duration can include time without energy transfer.

## Equipment information and freshness

`GET /sems-plant/api/equipments/<sn>/information`, with `deviceType=EV_CHARGER`
and the configured `pwId`, returns rows identified by `code`.
The observed `updateTime` was `2026-12-11 00:21:35`. It is exposed exactly as
reported, without substituting the request time, entity update time,
`addTime`, or session end time. The device serial/type are validated and
malformed/absent timestamps stay unknown. This optional endpoint has its own
60-second polling bound and uses the existing serialized session/request gate.

Allowlisted values are `updateTime`, `workStu`, `modelType`, `safetyFirm`,
`charGunNum`, `isHems`, and `addTime`. The latter remains administrative
metadata. Other captured rows were `picture`, `deviceName`, `sn`, `deviceType`
and `remark`; identifying/free-text values are excluded from diagnostics.
The timestamp establishes freshness for the equipment information report;
it does not prove that every separate energy/configuration endpoint updated
at exactly the same instant.

## Device capabilities and limits

Device-info keys captured were `productModel`, `ratedPower`, `pileThreeCodes`,
`pileGeneration`, `dashboardFunctions`, `moreDeviceControls`,
`evseOperationStatusPers`, `controlItemRanges`. These describe identity,
capabilities and control ranges, not additional energy readings.

Reported UI capabilities included reservation, estimated range, card
management, phase switching, grid purchase limit, always-charge and grid
control limits. Capability names alone do not validate their write protocol.
This patch therefore exposes their reported detail values without adding
untested commands. Existing capability/range handling is unchanged.

## Not present in the sample

No separate solar/grid energy counters, per-phase voltages/currents or CP
voltage were returned in the captured responses. `chargeFromGrid` is not a
grid energy meter. Those values must not be fabricated from these fields.

## Validation boundaries

Offline tests cover counter separation, zero/invalid/missing values, daily
rollover, matching charger/plant/type, bounded polling and recovery, reported
unit handling, API mapping, and exclusion of identifying/authentication fields.
No real charger control commands are exercised.
