# Kiểm thử

## Phần mềm

Từ repo root, sau khi cài dependency:

```powershell
.venv\Scripts\python.exe -m pytest backend/tests -q
.venv\Scripts\python.exe -m pytest tests/test_filming.py -q
python firmware/central-controller/tools/run_host_tests.py
python firmware/central-controller/tools/run_host_tests.py --admin-control
python firmware/central-controller/tools/run_host_tests.py --filming
python firmware/central-controller/tools/run_host_tests.py --debug
python firmware/locker-node/tools/run_protocol_smoke.py
```

Host C++ cần g++ C++17 và ArduinoJson đã được PlatformIO tải sau build Central.

Trong `mobile/`:

```powershell
npm ci
npm run lint
npm run typecheck
npm test
```

Backend dùng DB tạm và fake transport; host C++ không giao tiếp board. Các kết quả này không chứng minh servo/cảm biến/CoreIoT thật. [Kết quả được lưu](../docs/VALIDATION.md).

## Phần cứng và cloud

Theo [test plan](../docs/TEST_PLAN.md), [Central](../firmware/central-controller/HARDWARE_TEST.md), [Gateway](../gateway/README.md) và [Dashboard](../coreiot/HANDOVER_DASHBOARD.md). `coreiot/test5_telemetry.py` là smoke MQTT thủ công, không nằm trong pytest mặc định.
