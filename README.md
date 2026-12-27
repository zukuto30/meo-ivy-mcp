---
title: Meo Ivy MCP Tue Nhi
emoji: 🐱
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
---

# 🐱 Mèo Ivy MCP Server — Bé Tuệ Nhi (Lớp 5)

Máy chủ MCP kết nối trực tiếp tới **Điểm cuối MCP** trên `xiaozhi.me`, giúp trợ lý **chị Mèo Ivy** (trên firmware Loa Ting gốc) rút câu hỏi **ngẫu nhiên thật (Fisher-Yates chống lặp)** mà **không bao giờ tự bịa câu hỏi** sau 4–5 lượt.

## Kho dữ liệu sạch (1.456 mục)
- **430 câu trắc nghiệm 4 lựa chọn** (`120` câu Khoa học / Địa lý / Lịch sử / Tiếng Việt / Tiếng Anh chuẩn Lớp 5 + `310` câu Toán Lớp 4–5).
- **520 bài Toán đố giải từng bước** (`vi_gsm8k` đã lọc sạch).
- **506 từ vựng Tiếng Anh chuẩn Oxford A1–A2**.
- **Lưu thành tích sao & chuỗi ngày học** riêng cho Tuệ Nhi.

## Cách chạy nhanh trên PC (Windows)
1. Sao chép `.env.example` thành `.env`, dán link `wss://api.xiaozhi.me/mcp/?token=...` vào `MCP_ENDPOINT`.
2. Nhấp đúp `CHAY_TEST_PC.bat`.

## Cách chạy miễn phí 24/7 bằng tài khoản GitHub (không cần thẻ Visa)
- **Hugging Face Spaces (Docker Free):** Đăng nhập Hugging Face bằng GitHub → tạo New Space (SDK: **Docker**, Free CPU) → đẩy code lên → vào **Settings → Variables and secrets → New secret** tên `MCP_ENDPOINT` dán link `wss://api.xiaozhi.me/mcp/?token=...`.
- **Render Free Web Service:** Đăng nhập Render bằng GitHub → New Web Service chọn repo `meo-ivy-mcp` (tự nhận `Dockerfile`) → thêm Environment Variable `MCP_ENDPOINT` → gắn ping miễn phí 5 phút/lần vào `/health` bằng `cron-job.org` hoặc `UptimeRobot` để chạy 24/7 không ngủ.
