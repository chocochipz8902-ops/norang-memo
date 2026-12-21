# 노랑메모 (Norang Memo)

우분투 바탕화면에 붙여 쓰는 작고 둥근 메모지예요. 더블클릭하면 접히고, 다시 더블클릭하면 펼쳐져요.

> 이름은 임시예요. 아직 시험판(0.3.1)이에요.

![노랑메모 화면](preview.png)

## 할 수 있는 것

- **접기/펼치기**: 글자가 없는 빈 곳을 더블클릭
- **항상 위**: 다른 창을 열어도 가려지지 않음
- **비침 정도**: 네 단계로 조절
- **전부 숨기기/꺼내기**: 설정에서 켜면 `Super` + `K` (한 번 누르면 전부 숨기고, 다시 누르면 전부 꺼냄)
- **컴퓨터 켜면 자동으로 열기**: 설정에서 켜면 로그인할 때 메모가 저절로 떠요
- **자동 저장**: 내용, 위치, 크기, 접힌 상태를 기억
- **명령어 메모**: 영어단어장처럼 왼쪽에 명령어, 오른쪽에 뜻을 적고 클릭 한 번으로 복사
- **색 바꾸기**: 노랑, 분홍, 하늘, 연두, 보라, 먹색

지금은 모든 기능을 무료로 쓸 수 있어요.

## 내려받아 설치하기 (우분투 24.04)

1. 이 저장소의 `download` 폴더에서 `norang-memo_0.3.1_amd64.snap`을 누르고, 오른쪽 위 다운로드 버튼(아래 화살표)을 눌러요.
2. 터미널(`Ctrl` + `Alt` + `T`)에서:

```bash
sudo snap install --dangerous "$(xdg-user-dir DOWNLOAD)/norang-memo_0.3.1_amd64.snap"
```

3. 메모를 오른쪽 클릭 → **설정**에서 "컴퓨터 켜면 자동으로 열기"와 "Super+K로 전부 숨기기/꺼내기"를 켜요. 처음에는 둘 다 꺼져 있어요.

## 설치 파일 만들기

스냅 스토어용 (`snap/snapcraft.yaml`):

```bash
snapcraft pack
```

우분투 설치 파일(.deb):

```bash
./build.sh
sudo apt install ./pkg/norang-memo_0.3.1_all.deb
```

앱 목록에서 **노랑메모**를 누르면 켜져요. 지우려면 `sudo apt remove norang-memo`를 실행하세요.

우분투 24.04에서 확인했어요.

## 사용법

| 하고 싶은 것 | 방법 |
|---|---|
| 메뉴 열기 | 메모 맨 위를 오른쪽 클릭 |
| 옮기기 | 메모 맨 위를 잡고 끌기 |
| 크기 바꾸기 | 가장자리나 모서리 끌기 |
| 새 메모 | `Ctrl` + `N` |
| 닫기 (지워지지 않음) | `Ctrl` + `W` |
| 되돌리기 / 다시 하기 | `Ctrl` + `Z` / `Ctrl` + `Shift` + `Z` |

메모는 내 컴퓨터에만 저장돼요. 스냅 버전은 `~/snap/norang-memo/current/.local/share/norang-memo/memos.json`, .deb 버전은 `~/.local/share/norang-memo/memos.json`에 있어요.

## 파일 안내

| 파일 | 하는 일 |
|---|---|
| `norang_memo.py` | 앱 본체 (Python, GTK 3) |
| `norang-memo.desktop` | 앱 목록에 보이는 이름과 아이콘 정보 |
| `norang-memo.svg` | 앱 아이콘 |
| `build.sh` | 설치 파일(.deb) 만들기 |
| `snap/` | 스냅 스토어용 포장 설정과 메뉴 아이콘 |
