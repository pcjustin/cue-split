# cue_split

`cue_split.py` 會根據 `.cue` 檔中的曲目索引，將單一來源音訊切成多首曲目，輸出為 `FLAC` 或 `WAV`。

目前支援：

- `WAV`、`FLAC` 或 `APE` 作為來源音訊
- `FLAC` 或 `WAV` 作為輸出格式
- 自動帶入專輯、曲名、演出者、曲號等 metadata
- `FLAC` 輸出時可自動嵌入封面
- 可用 `--out` 指定輸出目錄

## 需求

- Python 3.10 以上
- `ffmpeg`
- `ffprobe`
- `metaflac`

說明：

- `ffmpeg` 用於切割與轉檔
- `ffprobe` 用於偵測輸出 `WAV` 時應使用的 PCM codec
- `metaflac` 用於把封面嵌入 `FLAC`

## 用法

```bash
python3 cue_split.py <cue_file> [--format {flac,wav}] [--out <output_dir>] [--level <0-12>] [--cover <image>]
```

### 參數

- `cue`
  - CUE 檔路徑
- `--format {flac,wav}`
  - 輸出格式，預設為 `flac`
- `--out <output_dir>`
  - 指定輸出目錄
  - 未指定時，預設輸出到 CUE 同目錄下的 `FLAC/` 或 `WAV/`
- `--level <0-12>`
  - FLAC 壓縮等級，預設為 `8`
  - 只有 `--format flac` 時有效
- `--cover <image>`
  - 指定封面圖片路徑，支援 `jpg`、`jpeg`、`png`
  - 若不指定，會自動在 CUE 同目錄尋找常見封面檔名
  - 傳入 `none` 可強制略過封面
  - 只有 `FLAC` 輸出時會嵌入封面

## 範例

切割成 FLAC，輸出到預設資料夾：

```bash
python3 cue_split.py "album.cue"
```

切割成 WAV，並指定輸出目錄：

```bash
python3 cue_split.py "album.cue" --format wav --out ./output
```

切割成 FLAC，指定壓縮等級：

```bash
python3 cue_split.py "album.cue" --format flac --level 8
```

指定封面：

```bash
python3 cue_split.py "album.cue" --cover cover.jpg
```

強制不嵌入封面：

```bash
python3 cue_split.py "album.cue" --cover none
```

## 封面自動偵測

若未指定 `--cover`，程式會優先尋找這些檔名：

- `cover.jpg`
- `cover.jpeg`
- `cover.png`
- `folder.jpg`
- `folder.jpeg`
- `folder.png`
- `front.jpg`
- `front.jpeg`
- `front.png`
- `artwork.jpg`
- `artwork.jpeg`
- `artwork.png`
- `albumart.jpg`
- `albumart.jpeg`
- `albumart.png`
- `album.jpg`
- `album.jpeg`
- `album.png`

若以上都找不到，則會退回同目錄中第一個符合副檔名的圖片檔。

## 支援的 CUE 內容

這支腳本適合處理「單一來源音訊檔」搭配的 CUE，例如：

```cue
PERFORMER "Artist"
TITLE "Album"
FILE "album.flac" FLAC
  TRACK 01 AUDIO
    TITLE "Track One"
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    TITLE "Track Two"
    INDEX 01 04:12:00
```

程式會讀取：

- `FILE`
- `PERFORMER`
- `TITLE`
- `REM DATE`
- `TRACK xx AUDIO`
- `INDEX 01`

## 限制

- 目前只支援單一來源音訊檔的 CUE
- 來源音訊只支援 `.wav`、`.flac` 與 `.ape`
- 只使用 `INDEX 01` 作為切點
- `WAV` 輸出不嵌入封面

## 輸出命名

輸出檔名格式為：

```text
NN. Track Title.flac
NN. Track Title.wav
```

其中不合法的檔名字元會自動替換成 `_`。
