# CoreIoT

Gateway PC đã có source gửi telemetry hai ngăn và nhận RPC qua MQTT Device API trên một Device đại diện hệ thống. Không dùng Gateway API `v1/gateway/*` và không coi đây là T15.

- [Gateway: cấu hình, telemetry và vận hành](../gateway/README.md).
- [Dashboard RPC quản trị](DASHBOARD_RPC.md): getStatus, mở/khóa ngăn trống theo kiểm tra Backend.
- [Dashboard, RuleChain và notification cần cấu hình trên tenant](HANDOVER_DASHBOARD.md).
- [Smoke MQTT dữ liệu thử](../tests/coreiot/test5_telemetry.py): chạy thủ công, không chứng minh thiết bị thật.

CoreIoT giám sát/hiển thị/cảnh báo; SQLite ở Backend giữ trạng thái nghiệp vụ. Không gửi SĐT, mã phòng, TOTP, password/token hoặc secret vào telemetry. MQTT ACK chỉ chứng minh broker nhận message, không chứng minh servo thực thi.

Repo chưa chứa export Dashboard/RuleChain hoặc bằng chứng nghiệm thu đầy đủ trên tenant thật. Không có token trong Git; cấu hình tại môi trường chạy theo `gateway/.env.example`.
