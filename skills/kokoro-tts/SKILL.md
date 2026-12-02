---
name: kokoro-tts
description: Chuyển văn bản thành giọng nói (text-to-speech, TTS) tiếng Việt bằng máy chủ Kokoro, xuất ra file audio .wav. Dùng skill này bất cứ khi nào người dùng muốn đọc to một đoạn văn, tạo voice/giọng đọc/lồng tiếng/audio từ text, "đọc giúp mình đoạn này", "chuyển thành giọng nói", "tạo file âm thanh", narration cho video, hoặc muốn xem/chọn giọng đọc (Mai Linh, Diễm Trinh, Đức An...) — kể cả khi họ không nhắc tới Kokoro hay TTS. Also use for any text-to-speech / voiceover / read-aloud / generate-speech request in Vietnamese.
---

# Kokoro TTS

Chuyển văn bản thành file WAV qua API Kokoro (tương thích FPT.AI TTS v5). Mọi thao tác đi qua `scripts/tts.py` (chỉ dùng thư viện chuẩn của Python 3) — script lo việc đọc cấu hình, gọi API, chờ audio render xong và tải file về, nên đừng tự viết lại bằng curl.

`scripts/tts.py` nằm cạnh file SKILL.md này. Bên dưới viết tắt là `tts.py`; hãy gọi bằng đường dẫn đầy đủ (`python3 <thư mục skill>/scripts/tts.py ...`), chạy từ thư mục làm việc của người dùng vì `.env.tts` được tìm ở thư mục hiện tại.

## Bước 1 — Kiểm tra cấu hình `.env.tts`

Cấu hình nằm ở file `.env.tts` trong thư mục làm việc hiện tại, gồm 2 biến:

```
TTS_HOST=   # base URL của máy chủ TTS, dạng https://<host> (không có / ở cuối)
TTS_KEY=    # api key
```

Mọi lệnh của `tts.py` tự kiểm tra việc này: nếu chưa có file thì script tạo `.env.tts` với hai biến để trống rồi dừng với `"status": "needs_config"`. Khi gặp status đó, **trước hết tự thêm `.env.tts` vào `.gitignore`** (xem bên dưới), rồi **dừng lại và báo người dùng điền `TTS_HOST` và `TTS_KEY`** (nói rõ đường dẫn file), chờ họ điền xong mới chạy lại. Đừng đoán hay tự bịa giá trị — key sai chỉ gây lỗi 401.

### Tự thêm `.env.tts` vào `.gitignore`

`TTS_KEY` là bí mật: không in nội dung key ra chat, và không để nó bị commit nhầm. Ngay khi `.env.tts` vừa được tạo (status `needs_config` do script vừa tạo file), agent **tự làm luôn, không cần hỏi**:

1. Kiểm tra thư mục làm việc có nằm trong git repo không (`git rev-parse --is-inside-work-tree`). Nếu không phải git repo thì bỏ qua bước này.
2. Dùng file `.gitignore` ở thư mục gốc của repo (`git rev-parse --show-toplevel`); chưa có thì tạo mới.
3. Nếu `.gitignore` chưa có dòng `.env.tts` (kiểm tra bằng `git check-ignore -q .env.tts`, hoặc grep nguyên dòng) thì thêm một dòng `.env.tts` vào cuối file (đảm bảo dòng trước đó đã xuống dòng, không ghi trùng).
4. Nếu `.env.tts` đã bị track từ trước (`git ls-files --error-unmatch .env.tts` thành công) thì `.gitignore` không có tác dụng — báo người dùng chạy `git rm --cached .env.tts`, đừng tự chạy.

Sau đó báo ngắn gọn cho người dùng rằng đã thêm `.env.tts` vào `.gitignore`.

## Bước 2 — Chọn giọng

- **Mặc định: Mai Linh (`mai_linh`)**. Nếu người dùng không nói gì về giọng thì dùng luôn, không hỏi.
- **Chỉ khi người dùng muốn chọn giọng** (vd "cho mình chọn giọng", "có những giọng nào", "đổi giọng khác"):
  1. Chạy `tts.py voices` → JSON `{"voices": [{"id": "mai_linh", "name": "Mai Linh"}, ...]}`.
  2. Hiển thị danh sách (tên + id) cho người dùng và hỏi họ chọn giọng nào. Bước này diễn ra trước khi tạo audio, vì người dùng đã nói rõ muốn tự chọn.
  3. Sau khi họ chọn mới chạy bước 3 với `--voice <id>`.
- Nếu người dùng nêu thẳng tên giọng (vd "đọc bằng giọng Đức An"), ánh xạ sang id (gọi `voices` để đối chiếu nếu không chắc) rồi dùng luôn, không cần hỏi lại.
- Nếu `voices` báo thiếu endpoint (HTTP 404), máy chủ chưa được cập nhật bản có `GET /hmi/tts/v5/voices` — báo người dùng cần deploy bản kokoro mới; trong lúc đó vẫn dùng được nếu họ biết id giọng.

## Bước 3 — Tạo giọng nói

```bash
tts.py speak --text "Xin chào các bạn"                       # giọng Mai Linh
tts.py speak --file bai-viet.txt --voice duc_an --speed 1     # đọc từ file
echo "Nội dung..." | tts.py speak --out audio/loi-chao.wav    # đọc từ stdin
```

| Tuỳ chọn | Ý nghĩa |
|---|---|
| `--voice ID` | id giọng, mặc định `mai_linh` |
| `--speed N` | -3 (chậm nhất) … 0 (bình thường) … 3 (nhanh nhất); chỉ đặt khi người dùng muốn đọc nhanh/chậm |
| `--out PATH` | nơi lưu; mặc định `./tts-output/<request_id>.wav` |
| `--timeout S` | số giây chờ audio render, mặc định 300 |

Với văn bản dài, ưu tiên `--file` hoặc stdin thay vì nhét vào `--text` để tránh lỗi escape dấu nháy/xuống dòng. Nếu người dùng đưa văn bản trong chat, ghi ra file tạm rồi dùng `--file`.

Giới hạn của máy chủ: **3 đến 30.000 ký tự** mỗi request. Với văn bản dài hơn, tách theo đoạn/câu thành nhiều request (mỗi lần một file), rồi báo người dùng danh sách file; chỉ ghép lại (vd bằng ffmpeg) nếu họ muốn một file duy nhất.

Server tự đọc số thành chữ (`101` → "một trăm linh một"), nên không cần viết lại số trong văn bản. Từ viết tắt/tên riêng tiếng Anh có thể đọc chưa chuẩn — đó là việc của từ điển phát âm phía server, chỉ cần nói với người dùng nếu họ phàn nàn.

## Bước 4 — Báo kết quả

Script in ra một JSON duy nhất. Với `"status": "ok"`, báo người dùng đường dẫn tuyệt đối trong trường `file`, giọng đã dùng và số ký tự. Link `async_url` là link công khai và tự xoá sau một thời gian (24 giờ trở lên tuỳ cấu hình server), nên ưu tiên file đã tải về.

| `status` | Việc cần làm |
|---|---|
| `needs_config` | Báo người dùng điền `.env.tts`, rồi dừng |
| `api_error` (401) | Key sai/bị thu hồi — nhờ người dùng kiểm tra `TTS_KEY` |
| `api_error` (400, "Unknown voice") | Id giọng sai — chạy `voices` để lấy id đúng |
| `api_error` (429) | Hàng đợi TTS đầy — đợi vài chục giây rồi thử lại |
| `network_error` | Không kết nối được `TTS_HOST` — kiểm tra URL/mạng |
| `timeout` | Audio chưa render xong (văn bản dài); thử tải lại `async_url` sau ít phút |
| `bad_input` | Văn bản ngoài khoảng 3–30.000 ký tự hoặc `--speed` ngoài -3..3 |

Chỉ mở file audio để nghe thử khi người dùng yêu cầu (`open <file>` trên macOS).
