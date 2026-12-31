# Horizon

Horizon brings Codex and Antigravity desktop activity to Wallpaper Engine on Windows. A ringed planet sits above a layered mountain range. As local readings arrive, the wallpaper adds daily usage charts, quota rings and separate API cost estimates. A corner can be reserved for your own desktop pet.

![Horizon with illustrative Codex activity and quota readings](Horizon/preview.jpg)

The preview uses synthetic data. A fresh installation starts with the landscape and clock.

## Install

1. Extract the full package into a writable folder that you plan to keep. The Windows installer uses Python 3.8 or later.
2. Run `Install.cmd` to install or update the wallpaper, start sync now and register Horizon Sync for this user's Windows sign-in. If you move the extracted folder, run the installer again from its new location.
3. Select **Horizon** in Wallpaper Engine. Use its properties to choose a background, adjust mouse parallax or hide the pet dock guides. Clear the image selection to restore the bundled illustration.

## Wallpaper settings

The settings panel is in Simplified Chinese. **主标题字号（%）** adjusts only the main Horizon title from 50% to 200% of its responsive size. The default is 100%. The title stays within the available screen height. Wallpaper text and saved custom labels keep their original language.

Select **Horizon** in the Installed tab and edit its properties in the right-hand panel. Text changes appear immediately. **主标题文字** (Title), **副标题文字** (Subtitle), **左上角品牌名称** (Brand name), the three section headings and **桌宠区域文字** (Pet dock label) accept custom text. Clear a field to hide its text. **背景图片** (Background image) opens the file picker. Turn **鼠标视差** (Mouse parallax) off for a stationary background.

The clock uses system time by default. **自定义时区** (Use custom UTC offset) switches the header clock and date to a fixed UTC offset in minutes (for example, 330 for UTC+05:30). Turn it off to return to local time. **显示时间和日期** (Show clock and date) controls visibility. Quota resets and sync timestamps always use local time.

**漂浮星尘** (Drift particles) adds a sparse layer of drifting white stars. **柱顶流光** (Spark bar glow) sweeps a highlight across the newest bar in each usage chart every 3.2 seconds. **额度环流光** (Orbit Glow) adds a clockwise light to the outer quota ring (7 seconds per turn) and a counterclockwise light to the inner ring (10.5 seconds). A single ripple marks a change in remaining quota. Turn it off to restore the original rotating marker. All three switches are on by default and work independently of mouse parallax and sync. The effects pause with Wallpaper Engine and respect reduced motion.

Four additional switches are enabled by default.

- **环境辉光** (Aurora ambient glow) moves a soft veil of light over the background. It samples the image locally and falls back to teal and amber if pixel access is unavailable.
- **数字滚动** (Rolling digits) slides changed digits vertically in fixed slots for counts, costs and quota percentages. A new number format appears directly.
- **任务运行光波** (Task wave) draws a waveform beneath active Codex tasks and fades out when they stop or data goes stale.
- **柱状图能量注入** (Chart charge) sends light up the latest bar when its daily usage increases. It works independently of Spark and skips initial loads and period changes.

**用量统计周期** (AI usage period) selects **7 天** (7 days) (default), **14 天** (14 days) or **30 天** (30 days). Both platforms use the same period on each wallpaper. The chart, total, estimated cost and pricing coverage include today and the previous local calendar dates, with today on the right. Each snapshot stores all three estimates so switching periods also works offline. Hover over the chart total for lifetime usage. Older snapshots show a dash for periods that require more data until the updated helper syncs.

### Multiple monitors

**桌面图标避让** (Desktop icon spacing) defaults to **自动** (Auto). At each sync the Windows helper measures the leftmost columns of desktop icons, up to one third of each work area. It shares only the reserved width per monitor with the wallpaper. Icon names and individual positions are not saved. The overlay adapts while the background stays in place. When icons are hidden, Auto restores the normal layout. Cloned screens share the largest required inset. For separate displays with identical resolutions, third-party launchers or a missing helper, select **手动** (Manual) and adjust **左侧图标预留宽度（%）** (Left icon area (%)) from 0 to 50. Select **关闭** (Off) to restore the original layout.

**适配复制模式下的多显示器** (Fit overlay to cloned displays) is enabled by default. While the sync helper runs, it reads the active Windows displays and their taskbar margins. Horizon keeps the clock, charts and pet dock inside the common visible area for centered clones and rearranges them on narrow screens. If each monitor is assigned Horizon independently, or only some monitors are in a clone group, turn this option off for a layout based on each wallpaper viewport.

The bundled illustration is a 3840 × 2160 PNG. If the Wallpaper Engine renderer cannot open an external image directly, the running Horizon sync helper loads the selected local PNG, JPEG, WebP, GIF or BMP at its original resolution. The background fills the canvas by default. Enable **显示完整背景图** (Show entire background image) to keep the full image visible on cloned displays. This can add borders and holds the image still.

### Timing controls

| Property | Range | Default |
| --- | --- | --- |
| Local sync interval (seconds) | 2–60 | 5 |
| Codex and Antigravity quota refresh (minutes) | 1–60 | 5 |
| Mark usage inactive after (minutes) | 1–120 | 10 |
| Mark sync offline after (seconds) | 5–300 | 35 |

Local sync changes both collection and display refresh. Quota refresh changes how often the companion requests quotas for both providers. Wallpaper Engine saves these properties. The wallpaper sends the two collector intervals to the companion over a loopback-only connection and resends them when the helper restarts. Multiple displays share the collector; the most recently applied collector settings take effect. Each wallpaper applies its own inactivity and offline indicators. The sync-loss timeout allows at least two local sync intervals plus five seconds for a delayed read.

## Telemetry

Horizon shows the landscape, title and clock until it has a usable sample. A readable Codex thread index, session activity or an account quota sample can bring up Codex. An Antigravity desktop usage sample brings up Antigravity. Each provider stays visible after its first sample. The local snapshot keeps the latest readings across wallpaper and helper restarts. Inactivity or a missed heartbeat changes the status to **Last known**. The marks, dial orbit and rotating dollar sign continue to animate while the last readings stay visible. Hover over a provider name to see its observation time. Fresh data updates its panel automatically.

While waiting for Codex, the wallpaper checks the local snapshot every two seconds at most, and the helper checks for local data at the same cadence between scans. A failed Codex quota request is retried after ten seconds. Successful queries use the configured quota interval.

### Antigravity desktop App

**Desktop quota rings (experimental, Windows).** Open the signed-in desktop App and check [Settings → Usage](https://antigravity.google/docs/plans/). Run `Check-Antigravity.cmd` for a one-time check. It prints a status, anonymous group numbers, percentages and local reset times. It never changes wallpaper data. With `ok`, run `Install.cmd` from the extracted folder and reselect Horizon in Wallpaper Engine. When upgrading from another folder, run the old folder's `Stop-Sync.cmd` first. Keep the new folder in place.

Horizon first runs [`agy usage --json`](https://antigravity.google/docs/cli/commands/usage/) with the CLI's current account. It looks for `agy.exe` in `%USERPROFILE%\.gemini\bin` and then `%LOCALAPPDATA%\agy\bin`. If the CLI is unavailable or returns no supported percentages, Horizon tries the running desktop App's local quota service. The status codes below describe that fallback. Check the active CLI account if your numbers differ from Settings → Usage.

The helper keeps only group names, measured percentages and timestamps for the wallpaper. Model groups rotate every ten seconds. The outer ring shows five hours and the inner ring shows the week. A single available window gets one labeled ring. Missing readings never become 0% or 100%. The last successful sample survives shutdown as a timestamped snapshot. Before the first reading the token chart keeps its original width.

If the check reports `closed`, start the desktop App. For `no_service`, `no_listener` or `not_ready`, wait until the App finishes loading and retry. For `not_authorized`, `http_*` or `no_percentages`, check what your account shows in Usage. Only share the status code and App version for troubleshooting. The helper retries unavailable services every 30 seconds. A successful read follows the shared quota refresh setting (default five minutes).

The header mark appears with the Antigravity name. A white highlight travels along its stationary outline, tracing more slowly when the wallpaper shows historical data. Hover over the mark for its status.

Use the desktop App normally. Horizon reads its local conversation transcripts under `~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/transcript.jsonl`. A new planner response activates the Antigravity row. When the App records token counters, Horizon shows today's recorded tokens, a daily chart and the total for the selected period. When today's records lack token counters, the panel displays response counts with their own unit. Check the App’s own numbers in **Settings → Usage**. [Desktop transcript location](https://antigravity.google/docs/hooks) · [App settings](https://antigravity.google/docs/settings)

**API estimate** below the Antigravity chart covers local planner responses in the selected period. Horizon reads the compact transcript, falling back to `transcript_full.jsonl` if needed. Each step is counted once per conversation. The helper prices uncached input, cache reads and output separately using [Gemini](https://aistudio.google.com/docs/pricing), [Google Cloud](https://cloud.google.com/model-garden/pricing) and [Claude](https://platform.claude.com/docs/en/about-claude/pricing) standard text rates checked on 2026-12-18. Flash and Argon promotion dates use the local day of each response. Gemini 3.1 Pro pricing uses the combined prompt length including cache reads.

Hover over the dollar amount for coverage. **PARTIAL** shows the subtotal of priced responses. **UNPRICED** means all responses lack a recognized model or complete token counters. The estimate excludes tools, cache storage, separate write fees and activity outside local planner responses. [Antigravity plan quotas and AI credits](https://antigravity.google/docs/plans/) follow separate rules.

### Codex

- **Tasks** counts active local Codex turns and cycles through their names. For a Chinese task title, the wallpaper shows the project name and a short session ID. An unfinished turn with no activity for 30 minutes drops out of the count until activity resumes.
- **Token usage** shows the sum of the visible daily bars, including archived session logs. Hover over the sum for the all-time total from the Codex thread index. Today is on the right. Hover over a bar to see its date and exact token count.
- **Quota remaining** shows the windows reported by the account, with reset times in local time. With five-hour and weekly quotas, the shorter window is the outer ring. The white arc shows the percentage remaining. Separate model quotas rotate every ten seconds.
- **API estimate** values local Codex responses in the selected period at standard API text-token rates. It counts cached reads, ordinary input and output (including reasoning) separately. Where supported, requests above 272,000 input tokens use 2x input and cache rates and 1.5x output rates for the entire request. [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) uses the same standard rates as GPT-6.2 Astra. With explicit [cache write counts by lifetime](https://developers.openai.com/api/docs/guides/prompt-caching), 30-minute and 12-hour writes cost 1.25x and 2.5x the applicable input rate. The estimate follows API pricing even when the ChatGPT plan waives the long-context premium. This USD estimate excludes subscription fees, tools and service-tier adjustments. **PARTIAL** means some responses could not be priced, for example because the model or cache-write retention tier was unavailable. If a response precedes its model metadata, Horizon reconciles it by turn ID. Hover over the amount for coverage, including confirmed ChatGPT auto-review safety checks at $0. [ChatGPT rate card](https://help.openai.com/en/articles/20001415-chatgpt-rate-card-enterprise-token-based-pricing) The helper ships with rates checked on 2026-12-13. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)
- Account quota is checked at the configured interval (five minutes by default). If the account query is unavailable, the latest usage snapshot carries a timestamp. After a reset passes, the dial keeps the last reported percentage and labels it **Last reported · reset passed** until a fresh reading arrives.
- The sync helper reads the local Codex session folder and creates a display summary in `status.js`. The source distribution excludes runtime snapshots.

## Privacy and redistribution

The Python helper reads local activity and uses the signed-in Codex app server to request account quotas. Wallpaper settings go to a token-protected loopback listener. The generated `status.js` may contain task names, usage, monitor geometry and a temporary control token. Keep that file private. To redistribute a clean copy, use `git archive HEAD` from the repository.

The MIT license covers the source, the bundled artwork and its preview. The artwork is generated from geometric primitives and seeded noise. To regenerate it, install NumPy and Pillow in a development environment and run `python art/render.py`. The wallpaper and its sync helper run without either library. Product names identify supported third-party applications.

## Start and stop sync

`Install.cmd` creates or updates **Horizon Sync** in the current user's Startup folder. Run `Stop-Sync.cmd` to stop the current helper and `Start-Sync.cmd` to resume it. To disable future automatic starts, open `shell:startup` and remove the **Horizon Sync** shortcut.

For a manual installation, copy the whole `Horizon` folder into `wallpaper_engine/projects/myprojects/`. Run these commands from the extracted package, substituting the installed project path.

```bat
Stop-Sync.cmd
timeout /t 6
Start-Sync.cmd --project "D:\SteamLibrary\steamapps\common\wallpaper_engine\projects\myprojects\Horizon"
```
