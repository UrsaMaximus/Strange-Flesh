# CLAUDE.md

Guidance for working in the Strange Flesh codebase. This file is loaded into context
automatically each session — keep it accurate when the architecture changes.

## What this is

Strange Flesh is a complete 2D side-scrolling beat-'em-up that runs in a browser canvas
and is packaged for desktop with Electron. It's an adult game by Greatest Bear Studios.
The repo holds all the JavaScript source; image and sound assets are **gitignored** (see
`.gitignore`) and distributed separately — so the game cannot fully run from a clean clone
without the media pack referenced in `README.md`.

There is no build step, no bundler, no package manager, and no framework. It is plain ES5
("var", function constructors, prototypes) served as static files. Do not introduce a build
system or rewrite to modules unless explicitly asked.

## Running it

- The game must be **served over HTTP** (file:// fails — browsers block its level/asset
  requests): `python3 serve.py` in the repo root serves it no-cache on :8000, then open
  `http://localhost:8000/index.html` (or `/editor.html`). The playtest skill uses this
  same server headlessly.
- **`index.html`** → the game. Loads only `StrangeFlesh.js`, which then pulls in every other
  file via the `include()` helper (dynamic `<script>` injection). The full load order lives in
  `StrangeFlesh.js` right after the `include` definition — **if you add a new file, you must add
  an `include()` line there**, ordered after its dependencies.
- **`editor.html`** → the level editor. Loads `StrangeEdit.js` (a parallel entry point that
  reuses most of the same entity/level code with `isEditor = true`).
- Electron integration is guarded by a `typeof(process)` check at the top of `StrangeFlesh.js`;
  `BrowserWindow`/`app` are only set under Electron and used for window sizing/fullscreen.

## Core architecture (StrangeFlesh.js)

`StrangeFlesh.js` is the engine entry point and owns all the important globals: `c`/`ctx`
(internal render canvas + context), `displayC`/`displayCtx` (the on-screen canvas), `camera`,
`player`, `level`, `overlays`, `menuStack`, `settings`, `controller`, `hud`.

Two independent loops:
- **`tick()` → `updateAll()`** runs on a `setInterval` at `fps` (default 60). All game logic
  lives here: entity updates, attacks, effects, level update, camera, input polling, player
  respawn/death handling. Gated by `GlobalResourceLoader.AllReady()`.
- **`drawAll()`** runs on `requestAnimationFrame`. Renders background → entities (depth-sorted)
  → foreground → debug → overlays, then `blitInternalBuffer()` copies the internal `c` canvas to
  the display canvas. An `updated` flag throttles draw to one frame per update.

**Rendering model:** the game renders to a small internal canvas (`nativeRenderWidth`×
`nativeRenderHeight`, 640×360) and scales it up to the display. Gameplay/UI coordinates are
expressed in a **1920×1080 virtual space**; code multiplies by `ratioTo1080p` (`c.height/1080`)
to map into the render canvas. `getVirtualScreenWidth()` returns the current virtual width
(1920 at 16:9, wider in widescreen mode). **Never hardcode 1920** for full-width fills or
right-edge anchoring — use `getVirtualScreenWidth()`. `resizeCanvas()` handles window resizing,
DPI/retina, render-quality snapping, and low-framerate fallback scaling.

**State / screen flow:** `menuStack` is a stack of full-screen modal screens (menus, cutscenes,
transitions, game-over). When non-empty, the top item's `Update()`/`Draw()` take over and normal
gameplay is suspended. `overlays` is a separate always-drawn list (HUD, EnemyInfo, DebugOverlay,
GlobalLight). Game start flow: `StrangeFlesh()` → title card → `resetGame()` → load `level0` →
opening cutscene → `MainMenu`.

**Save/settings:** `saveGame()`/`loadGame()` serialize to `localStorage[storageKey("SavedGame")]`
(player state + per-level descriptors). `saveSettings()`/`loadSettings()` use
`localStorage[storageKey("GameSettings")]`. **Every localStorage key goes through
`storageKey()`** (prefix `StrangeFleshCE.`), because itch.io serves many games from one origin;
`migrateLegacyStorage()` copies old unprefixed saves once.
`settings` defaults are defined inline in `loadSettings()` and only known keys are merged from
storage. Debug keys (toggle with `B`, then F/G/H/T/Y/P/etc.) are wired in `keyDown()` and only
active when debug is unlocked.

**Modes besides the story:** the main menu also starts **Lairs** (`Lairs.js`, a self-running
showcase) and **Arcade** (`Arcade.js`, wave survival for a score). Both build their level in
code, set a global flag (`lairsMode`, `arcadeMode`) and are torn down by `endLairsMode()` /
`endArcadeMode()`, which `resetGame()` calls: every way out of a mode goes through
`resetGame()`. Arcade's director is an overlay; its tunables (waves, scoring, lives) are the
`ARCADE_*` vars at the top of `Arcade.js`. The best score is `localStorage[storageKey("ArcadeBest")]`;
`saveGame()` does nothing while `arcadeMode` is set, so a run can't touch the story save.

## Entities

There is **no class inheritance**. Entities are constructor functions whose prototypes are
assembled from shared free functions defined in `WalkingEntity.js` (named `EntityInit`,
`EntityUpdate`, `EntityHit`, `EntityDraw`, `EntityChangeState`, `EntityCollisionDetection`,
`EntityCapture`, etc.). A typical enemy file ends with a block like:

```js
OfficeAngel.prototype.Init    = EntityInit;
OfficeAngel.prototype.Update  = EntityUpdate;
OfficeAngel.prototype.Hit     = EntityHit;
// ...assign each shared behavior, then override the ones that differ:
OfficeAngel.prototype.UpdateState     = function() { /* per-entity state machine */ };
OfficeAngel.prototype.animationSetup  = function() { /* register animation states */ };
OfficeAngel.prototype.DrawSprite      = function() { /* ... */ };
```

To create/modify an entity: copy this assignment pattern, then override `UpdateState`,
`animationSetup`, `DrawSprite`, and combat tuning. The big per-entity state machine lives in
each entity's `UpdateState` and switches on `this.state` (values from `States` in
`EntityStates.js`).

**States** (`EntityStates.js`): `States` is a flat enum of ~60 states (Walk, Run, BasicAttack,
Grab, Captive, Corrupt, SmokeKiss, etc.). Helper predicates — `IsInvulnerable`, `IsAttackable`,
`IsCaptive`, `IsCorrupt`, `IsPassthrough`, `IsKnockedBack`, `IsCapableOfThought` — classify a
state and are used pervasively in combat and AI. When adding a state, also update the relevant
predicates or behavior will be subtly wrong.

**AI** (`AICore.js` + `BasicAIController.js` + per-enemy `*AI` constructors): AI is a separate
object on `entity.ai`. `AICore` runs a queue of *action* objects (`FollowTargetAction`,
`ChaseAttackAction`, `FleeAction`, `GoToPointAction`, `AttackTargetAction`, `WaitAction`, …),
each with `Update()`/`Complete()`. Per-enemy AI files (e.g. `OfficeAngelAI`, `BottleyAI`,
boss phases in `Joe5.js`) decide which actions to queue. `entity.ai = null` makes an entity
inert / player-controlled. `ai.Flush()` cancels current actions (used on freeze, capture, death).

**Input** (`Controller.js` / `PlayerInputController.js`): `Controller` is the abstract button
state object every entity reads (`controller.left`, `.punch`, `.jump`, `startActivate()`, …).
AI entities own a plain `Controller` the AI drives; the human player's entity points
`this.controller` at the global `controller`, a `PlayerInputController` that maps keyboard +
gamepad (via `GamepadButtonMonitor`) to the same interface. Keybinds live in `settings` and are
applied in `loadSettings()`/`saveSettings()`. On phones/tablets, `TouchControls.js` (global
`touchControls`) draws an HTML D-pad + buttons over the canvas and presses the same
`controller.*KeyDown/KeyUp` functions; `settings.touchControls` is Auto/On/Off.

**Combat** (`Combat.js`): `Attack` objects describe a hitbox + damage payload (`damageDealt`,
`corruptionDealt`, `staminaDrained`, `hitStunDealt`, `intoxicationDealt`, alliance). Live attacks
are registered in the global `activeAttacks` array, updated each frame, and call `EntityHit` on
entities they overlap. Entities have `health`, `stamina`, `sexMeter`, and an `alliance`
(0 = neutral, 1 = player side, 2 = enemy). The game's hook is "corruption": enemies are defeated
either by knockout (domination) or by being corrupted/seduced (the sex mechanics), tracked via
`enemiesDispatched` / `enemiesCorrupted` / `totalEnemies`.

**Animation** (`Animation.js`): `AnimationModel` (one per entity, `this.animationModel`) is a
state machine of named `AnimationState`s built from sprite sheets. Entities register states in
`animationSetup()` and switch with the model's `ChangeState`. Supports decorator layers,
duration-in-seconds vs frames, and transition/activation frame queries used to sync gameplay
events (e.g. "spawn the hitbox on the frame the punch lands").

## Levels

Levels are JSON in `levels/level0.txt`…`level6.txt` (plus `staircase_test.txt`). A level
descriptor holds metadata (`musicTrack`, `displayName`, `spawnPosition`, `gameOverScreen`) plus
parallel arrays: `entities`, `effects`, `foreground`, `background`, `skirmishes`, `transitions`,
`collisionMask`, `cameraMask`. Each object is serialized by `descriptorObjectType` (its
constructor name) + its whitelisted editor/runtime properties.

`Level.js` handles load/serialize/lifecycle:
- **Loading**: `LoadFromLevelDescriptor` reconstructs objects via `GenerateObjectFromSubDescriptor`,
  which does `stringToFunction(descriptorObjectType)` then copies only properties listed in each
  object's `editorProperties`/`runtimeProperties` (see `isEditorProperty`). New serializable
  fields on an entity must be added to those arrays or they won't persist.
- **Lifecycle**: `Start()` spawns the player, captures enemies into skirmish boxes, and queues
  off-screen entities for scroll-triggered spawning (`entitiesToSpawn`, sorted by X).
  `Freeze()`/`Thaw()` snapshot a level when leaving/returning so progress persists across level
  changes; `GenerateDescriptor()` is the inverse of load and is what save games store.
- **Collision**: `collisionMask` (world) and `cameraMask` (camera limits) are `LevelCollisionMask`
  line sets; `Collide()`/`PlaceWithCollision()` do continuous collision resolution.
- **Skirmishes** (`SkirmishBox.js`): trigger regions that lock the player in and gate progress
  until all contained enemies are defeated. **Transitions** (`TransitionBox.js`) move the player
  between levels.

The level editor (`StrangeEdit.js`, `editor.html`) reads/writes this same format and is the
intended tool for level changes — hand-editing the JSON is possible but fragile.

**Edition and version:** `GAME_EDITION` and `GAME_VERSION` at the top of `StrangeFlesh.js` are
drawn under the main-menu logo; bump `GAME_VERSION` (`1.5-ce.N`) for each release. This is an
unofficial edition, so keep it labelled as one.

**Publishing:** `python3 tools/itch/build.py` writes the itch.io upload zip to `dist/`
(runtime files only, plus the top-level art in `new_images/`) and fails on asset paths whose
letter case doesn't match the files, since itch's servers are case-sensitive.

## Tests

`node tests/run.js` runs the automated tests (about 40 s; needs the media pack, Chrome,
and the playtest skill's `node_modules`). Details, the `SFTest` API and how to write a
test are in `tests/README.md`. Run it after any gameplay change.

- The game's source has **no test hooks**. `tests/hooks.js` and `tests/bot.js` are
  injected into the page by the runner; keep it that way rather than adding
  `if (testing)` branches to game code.
- Tests step the game themselves: one frame = `updateAll()` then `drawAll()`, with a
  seeded `Math.random`. The draw is required: some gameplay reads animation flags
  (`lastFrameWasTransition`, `lastDisplayedFrameIndex`) that only `Animation.GetFrame()`
  refreshes, and that is only called while drawing.
- **Any gameplay change breaks the replay tests** (`tests/recordings/`), intended or not.
  If the change was intended, re-baseline: `node tests/run.js --filter replay --update`.
- `tests/scenarios/11-known-issues.js` holds tests for known game bugs; they are listed
  as `known` and do not fail the run. Remove a test's `known` field once its bug is fixed.
- Tests should pass on any seed: check with `--seed 2`, `--seed 3`, … before committing.

## Sprites and art tools

`docs/sprites.md` is the reference for the sprite sheet format (PNG + `.txt` JSON), the
centre point and mirroring, animation timing, decorator layers and the frame-index hooks
gameplay uses. Read it before changing an `animationSetup()` or adding art.

- **`tools/sprites/spritesheet.py`** (`pack`, `unpack`, `compare`; Python 3 + Pillow) turns a
  folder of frame PNGs into a sheet. New sheets are made with it, never by hand-editing
  offsets. `node tools/sprites/roundtrip.js` proves it against the running game.
- **`tools/sprite-viewer/`** (`http://localhost:8000/tools/sprite-viewer/` under `serve.py`) is
  a third entry point beside the game and the editor: it plays any entity's animation
  states, or any sheet, with centre point, hit boxes and the mirrored version. It keeps its
  own copy of the engine `include()` list in `viewer.js`; a new engine file that entities
  need at construction time must be added there too, as in `StrangeEdit.js`.
- `docs/art-style.md` and `docs/art-options.md` cover what the art looks like and how to
  get more. `tools/README.md` documents every tool.
- **Never commit art.** `images/` and `new_images/` are gitignored; frames unpacked from a
  sheet go in `new_images/` or outside the repo, never under `tools/` or `docs/`.

## Conventions & gotchas

- **ES5 only**, `var`, prototype assignment, function-constructor "classes". Match the
  surrounding style; semicolons after function-expression assignments are normal here.
- **Coordinates are virtual 1920×1080**; map with `ratioTo1080p`/`getVirtualScreenWidth()`,
  never raw pixels of the render canvas.
- **Adding a file** requires an `include()` line in `StrangeFlesh.js` (and likely the editor).
- **Adding a serialized entity property** requires updating that entity's
  `editorProperties`/`runtimeProperties`.
- Globals are genuinely global (no modules); `ResourceLoader.js` creates `GlobalResourceLoader`
  and `Music.js` creates `GlobalMusic`. Many files depend on load order.
- Assets are absent from the repo; features touching new art/sound can't be fully verified
  without the media pack.
- **Memory is a real limit on phones**, so loading is deliberately frugal. Sprite sheets exist
  once and are mirrored at draw time (`drawImageFlipped`), never stored flipped. Music
  (`AddDeferredAudioResource`) isn't part of the startup load and doesn't gate `AllReady()`:
  `Music.setTrack()` loads the selected track and frees the others, so a segment's
  `sound.buffer` is null unless its track is selected. Sound effects still load at startup.

## Current in-progress work

Recent uncommitted/branch work has been **modernization**, not new content: Electron 18 upgrade,
gamepad support fixes, and a **variable / widescreen aspect-ratio** feature (dynamic render
width via `getVirtualScreenWidth()`, a "widescreen" settings toggle, and replacing hardcoded
`1920` references across HUD/overlays). When touching rendering or HUD layout, preserve the
"use the dynamic virtual width" rule above.
