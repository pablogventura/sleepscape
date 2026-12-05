<script lang="ts">
  import { flushSync, onMount } from "svelte";
  import "./app.css";
  import { api } from "./lib/api";
  import { fill, messages, type Language } from "./lib/i18n";

  type Source = {
    id: string;
    name: string;
    name_en: string;
    category_id: string;
    description: string;
    description_en: string;
  };
  type Category = { id: string; name: string; name_en: string };
  type SessionSource = { source_id: string; slider: number; enabled: boolean };
  type Session = {
    id: string;
    name: string;
    state: string;
    master_slider: number;
    destinations?: string[];
    timer_remaining_seconds?: number | null;
    sources: SessionSource[];
  };
  type Device = { entity_id: string; name: string; state: string; simulated?: boolean; compatible: boolean };
  type Preset = { id: string; name: string; name_en: string; description: string; description_en: string };

  const LIVE_STATES = new Set(["PLAYING", "DEGRADED", "RECONNECTING", "STARTING", "STOPPING"]);

  let language = $state<Language>("es");
  let view = $state("mixer");
  let sources = $state<Source[]>([]);
  let categories = $state<Category[]>([]);
  let sessions = $state<Session[]>([]);
  let devices = $state<Device[]>([]);
  let presets = $state<Preset[]>([]);
  let sessionId = $state("");
  let deviceId = $state("");
  let query = $state("");
  let categoryId = $state("all");
  let error = $state("");
  let notice = $state("");
  let ready = $state(false);
  let busy = $state("");
  let emergencyArmed = $state(false);
  let showDiagnostics = $state(false);
  let timerMinutes = $state(30);
  let roomName = $state("");
  let calibration = $state<{ title: string; points: string[]; reference: string } | null>(null);
  let diagnostics = $state("");
  let canRecord = $state(false);
  let draftSliders = $state<Record<string, number>>({});
  let draftMaster = $state<number | null>(null);
  let mixTimer: ReturnType<typeof setTimeout> | undefined;
  let mixFlight = false;
  let mixPending = false;

  const text = $derived(messages[language]);
  const session = $derived(sessions.find((item) => item.id === sessionId) ?? sessions[0]);
  const live = $derived(session ? LIVE_STATES.has(session.state) : false);

  function named<T extends { name: string; name_en: string }>(item: T): string {
    return language === "en" && item.name_en ? item.name_en : item.name;
  }

  function described(item: Source | Preset): string {
    return language === "en" && item.description_en ? item.description_en : item.description;
  }

  function deviceName(entityId: string): string {
    return devices.find((device) => device.entity_id === entityId)?.name ?? "";
  }

  function speakerId(): string {
    if (live) return session?.destinations?.[0] ?? deviceId;
    return deviceId;
  }

  function speakerName(): string {
    return deviceName(speakerId());
  }

  function sliderOf(sourceId: string): number {
    return session?.sources.find((item) => item.source_id === sourceId)?.slider ?? 0;
  }

  function sliderValue(sourceId: string): number {
    return draftSliders[sourceId] ?? sliderOf(sourceId);
  }

  function masterValue(): number {
    return draftMaster ?? session?.master_slider ?? 0;
  }

  function levelWord(slider: number): string {
    if (slider <= 0.01) return text.levelOff;
    if (slider < 0.35) return text.levelLow;
    if (slider < 0.7) return text.levelMid;
    return text.levelHigh;
  }

  function statusLine(): string {
    if (busy === "play") return deviceId ? fill(text.connecting, { name: deviceName(deviceId) || text.speaker }) : text.preparing;
    if (busy === "stop") return text.lowering;
    const state = session?.state ?? "STOPPED";
    const name = speakerName();
    if (state === "STARTING") return text.rising;
    if (state === "STOPPING") return text.lowering;
    if (state === "RECONNECTING") return text.reconnecting;
    if (state === "DEGRADED") return text.degraded;
    if (state === "ERROR") return text.failedAudio;
    if (state === "PLAYING") return name ? fill(text.playingOn, { name }) : text.playingLocal;
    return text.silent;
  }

  function playLabel(): string {
    if (busy === "play") return text.connectingShort;
    if (busy === "stop" || session?.state === "STOPPING") return text.lowering;
    const name = speakerName();
    if (live) return name ? fill(text.stopOn, { name }) : text.stop;
    return deviceId ? fill(text.playOn, { name: deviceName(deviceId) }) : text.prepareMix;
  }

  function roomStatus(item: Session): string {
    const name = deviceName(item.destinations?.[0] ?? "");
    if (item.state === "PLAYING") return name ? fill(text.playingOn, { name }) : text.playingLocal;
    if (item.state === "STARTING") return text.rising;
    if (item.state === "STOPPING") return text.lowering;
    if (item.state === "RECONNECTING") return text.reconnecting;
    if (item.state === "DEGRADED") return text.degraded;
    if (item.state === "ERROR") return text.failedAudio;
    return text.silent;
  }

  const anySounding = $derived(sources.some((source) => sliderValue(source.id) > 0));
  const shown = $derived.by(() => {
    const needle = query.trim().toLowerCase();
    const matched = sources.filter((source) => named(source).toLowerCase().includes(needle));
    const chosen = categoryId === "on" && !matched.some((source) => sliderValue(source.id) > 0) ? "all" : categoryId;
    const filtered =
      chosen === "on"
        ? matched.filter((source) => sliderValue(source.id) > 0)
        : chosen === "all"
          ? matched
          : matched.filter((source) => source.category_id === chosen);
    return filtered;
  });

  function replaceSession(updated: Session): void {
    sessions = sessions.map((item) => (item.id === updated.id ? updated : item));
  }

  function queueMix(): void {
    mixPending = true;
    if (mixTimer !== undefined || mixFlight) return;
    mixTimer = setTimeout(() => {
      mixTimer = undefined;
      void sendMix();
    }, 40);
  }

  async function sendMix(): Promise<void> {
    if (!session || mixFlight || sources.length === 0) return;
    mixFlight = true;
    mixPending = false;
    const targetId = session.id;
    const master = masterValue();
    const body = {
      master_slider: master,
      sources: sources
        .map((source) => ({ source_id: source.id, slider: sliderValue(source.id), enabled: true }))
        .filter((item) => item.slider > 0),
    };
    try {
      const updated = await api<Session>(`sessions/${targetId}/mix`, { method: "PATCH", body: JSON.stringify(body) });
      sessions = sessions.map((item) => (item.id === updated.id ? { ...updated, master_slider: master } : item));
    } catch (reason) {
      error = reason instanceof Error ? reason.message : text.requestFailed;
    } finally {
      mixFlight = false;
      if (mixPending) queueMix();
    }
  }

  function setSourceSlider(sourceId: string, slider: number): void {
    draftSliders[sourceId] = slider;
    queueMix();
  }

  function setMasterSlider(slider: number): void {
    draftMaster = slider;
    queueMix();
  }

  async function refreshSessions(): Promise<void> {
    try {
      sessions = await api<Session[]>("sessions");
    } catch {
      // Keep the last sentence on screen and try again while the room is changing.
    }
  }

  $effect(() => {
    const state = session?.state;
    if (state !== "STOPPING" && state !== "STARTING" && state !== "RECONNECTING") return;
    const timer = setInterval(() => {
      void refreshSessions();
    }, 700);
    return () => clearInterval(timer);
  });

  async function refresh(): Promise<void> {
    const catalog = await api<{ categories: Category[]; sources: Source[]; presets: Preset[] }>("catalog");
    categories = catalog.categories;
    sources = catalog.sources;
    presets = catalog.presets;
    sessions = await api<Session[]>("sessions");
    if (!sessionId && sessions[0]) sessionId = sessions[0].id;
    devices = await api<Device[]>("devices");
    const current = sessions.find((item) => item.id === sessionId) ?? sessions[0];
    if (!deviceId && current?.destinations?.[0]) deviceId = current.destinations[0];
  }

  async function togglePlayback(): Promise<void> {
    if (!session || busy) return;
    error = "";
    if (live) {
      busy = "stop";
      flushSync();
      try {
        replaceSession(await api<Session>(`sessions/${session.id}/stop`, { method: "POST" }));
        notice = "";
      } catch {
        error = text.stopFailed;
      } finally {
        busy = "";
      }
      return;
    }
    busy = "play";
    notice = "";
    flushSync();
    try {
      replaceSession(
        await api<Session>(`sessions/${session.id}/play`, {
          method: "POST",
          body: JSON.stringify({ destinations: deviceId ? [deviceId] : [] }),
        }),
      );
      if (!deviceId) notice = text.preparing;
    } catch {
      error = text.playFailed;
    } finally {
      busy = "";
    }
  }

  async function applyPreset(preset: Preset): Promise<void> {
    if (!session || busy) return;
    busy = "preset";
    error = "";
    draftSliders = {};
    draftMaster = null;
    try {
      replaceSession(
        await api<Session>(`sessions/${session.id}/preset`, {
          method: "POST",
          body: JSON.stringify({ preset_id: preset.id }),
        }),
      );
      notice = fill(text.mixReady, { name: named(preset) });
      view = "mixer";
    } catch {
      error = text.presetFailed;
    } finally {
      busy = "";
    }
  }

  async function applyTimer(): Promise<void> {
    if (!session || busy) return;
    busy = "timer";
    error = "";
    const minutes = Math.max(0, Math.round(Number(timerMinutes) || 0));
    try {
      replaceSession(
        await api<Session>(`sessions/${session.id}/timer`, {
          method: "POST",
          body: JSON.stringify({ seconds: minutes <= 0 ? null : minutes * 60 }),
        }),
      );
      notice = minutes <= 0 ? text.timerCleared : fill(text.timerSet, { n: minutes });
    } catch {
      error = text.timerFailed;
    } finally {
      busy = "";
    }
  }

  async function confirmEmergency(): Promise<void> {
    if (busy) return;
    busy = "emergency";
    error = "";
    try {
      await api("emergency-stop", { method: "POST" });
      await refresh();
      notice = text.emergencyDone;
      emergencyArmed = false;
    } catch {
      error = text.emergencyFailed;
    } finally {
      busy = "";
    }
  }

  async function createRoom(): Promise<void> {
    const name = roomName.trim();
    if (!name || busy) return;
    busy = "room";
    error = "";
    try {
      const created = await api<Session>("sessions", { method: "POST", body: JSON.stringify({ name }) });
      sessions = [...sessions, created];
      sessionId = created.id;
      roomName = "";
      notice = fill(text.roomCreated, { name });
    } catch {
      error = text.requestFailed;
    } finally {
      busy = "";
    }
  }

  async function upload(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    error = "";
    const body = new FormData();
    body.append("file", file);
    const response = await fetch("api/v1/assets/upload", { method: "POST", body });
    notice = response.ok ? text.uploadDone : "";
    if (!response.ok) error = text.uploadFailed;
    input.value = "";
  }

  async function record(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia || busy) return;
    busy = "record";
    error = "";
    notice = text.recording;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.ondataavailable = (item) => chunks.push(item.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        const body = new FormData();
        body.append("file", blob, "recording.webm");
        const response = await fetch("api/v1/assets/upload", { method: "POST", body });
        notice = response.ok ? text.recordDone : "";
        if (!response.ok) error = text.uploadFailed;
        busy = "";
      };
      recorder.start();
      setTimeout(() => recorder.stop(), 4000);
    } catch {
      error = text.recordFailed;
      notice = "";
      busy = "";
    }
  }

  async function loadDiagnostics(): Promise<void> {
    if (showDiagnostics) {
      showDiagnostics = false;
      return;
    }
    try {
      diagnostics = JSON.stringify(await api("diagnostics"), null, 2);
      showDiagnostics = true;
    } catch {
      error = text.requestFailed;
    }
  }

  onMount(async () => {
    language = navigator.language.toLowerCase().startsWith("en") ? "en" : "es";
    document.documentElement.lang = language;
    document.documentElement.classList.add("force-dark");
    canRecord = window.isSecureContext && Boolean(navigator.mediaDevices?.getUserMedia);
    try {
      await refresh();
      calibration = await api("calibration?lang=" + language);
    } catch (reason) {
      error = reason instanceof Error ? reason.message : text.requestFailed;
    } finally {
      ready = true;
    }
  });

  $effect(() => {
    document.documentElement.lang = language;
  });
</script>

<div class="app">
  <nav class="top">
    {#each ["mixer", "presets", "rooms", "settings"] as item}
      <button class:active={view === item} onclick={() => (view = item)}>{text[item as "mixer" | "presets" | "rooms" | "settings"]}</button>
    {/each}
    <button class="lang" onclick={() => (language = language === "es" ? "en" : "es")} aria-label={text.language}>
      {language === "es" ? "EN" : "ES"}
    </button>
  </nav>
  <main>
    {#if !ready}
      <p class="status">{text.loading}</p>
    {:else}
      {#if error}<p class="danger" role="alert">{error}</p>{/if}
      {#if notice}<p class="notice" role="status">{notice}</p>{/if}

    {#if view === "mixer" && session}
      <h1>{session.name}</h1>
      <p class="status" class:waiting={busy === "play" || busy === "stop"} role="status" aria-live="polite">{statusLine()}</p>

      <section class="panel">
        <div class="speaker-row">
          <label class="field">{text.speaker}
            <select bind:value={deviceId} disabled={live || Boolean(busy)}>
              <option value="">{text.noDevice}</option>
              {#each devices as device}
                <option value={device.entity_id} disabled={!device.compatible || device.state === "unavailable"}>
                  {device.name}{device.simulated ? ` (${text.simulated})` : ""}
                </option>
              {/each}
            </select>
          </label>
          <button class="primary play" class:waiting={busy === "play" || busy === "stop"} onclick={togglePlayback} disabled={Boolean(busy) || session.state === "STOPPING"} aria-busy={busy === "play" || busy === "stop"}>
            {playLabel()}
          </button>
        </div>
        {#if !deviceId && !live}<p class="hint">{text.noSpeaker}</p>{/if}
      </section>

      <section class="panel">
        <label class="field">{text.master} <span class="level">{levelWord(masterValue())}</span>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            aria-valuetext={levelWord(masterValue())}
            value={masterValue()}
            oninput={(event) => setMasterSlider(Number((event.currentTarget as HTMLInputElement).value))}
          />
        </label>
        <p class="hint">{text.masterDelay}</p>
      </section>

      <div class="presets">
        {#each presets as preset}
          <button onclick={() => applyPreset(preset)} disabled={Boolean(busy)}>{named(preset)}</button>
        {/each}
      </div>

      <section class="panel">
        <div class="timer-row">
          <label class="field">{text.timerLabel}
            <input type="number" min="0" max="240" bind:value={timerMinutes} aria-label={text.minutes} />
          </label>
          <button onclick={applyTimer} disabled={Boolean(busy)}>
            {Number(timerMinutes) <= 0 ? text.timerClear : fill(text.timerButton, { n: Math.max(0, Math.round(Number(timerMinutes) || 0)) })}
          </button>
        </div>
        {#if session.timer_remaining_seconds}
          <p class="hint">{fill(text.timerLeft, { n: Math.max(1, Math.ceil(session.timer_remaining_seconds / 60)) })}</p>
        {/if}
      </section>

      <label class="field">
        <input class="search" placeholder={text.search} bind:value={query} aria-label={text.search} />
      </label>
      <div class="chips">
        <button class:active={categoryId === "all"} onclick={() => (categoryId = "all")}>{text.allCategories}</button>
        {#if anySounding}
          <button class:active={categoryId === "on"} onclick={() => (categoryId = "on")}>{text.sounding}</button>
        {/if}
        {#each categories as category}
          <button class:active={categoryId === category.id} onclick={() => (categoryId = category.id)}>{named(category)}</button>
        {/each}
      </div>
      <div class="sources">
        {#each shown as source}
          <article class="source" class:quiet={sliderValue(source.id) <= 0} class:live={sliderValue(source.id) > 0}>
            <header>
              <strong>{named(source)}</strong>
              {#if sliderValue(source.id) > 0}<span class="mark">{text.activeMark}</span>{/if}
            </header>
            {#if described(source)}<p class="muted">{described(source)}</p>{/if}
            <input
              type="range"
              min="0"
              max="1"
              step="0.01"
              aria-label={named(source)}
              value={sliderValue(source.id)}
              oninput={(event) => setSourceSlider(source.id, Number((event.currentTarget as HTMLInputElement).value))}
            />
          </article>
        {:else}
          <p class="muted">{query ? text.emptySearch : text.emptyCategory}</p>
        {/each}
      </div>

      <section class="emergency">
        {#if emergencyArmed}
          <p>{text.emergencyExplain}</p>
          <div class="action-row">
            <button onclick={confirmEmergency} disabled={busy === "emergency"}>{text.emergencyNow}</button>
            <button onclick={() => (emergencyArmed = false)}>{text.emergencyBack}</button>
          </div>
        {:else}
          <button onclick={() => (emergencyArmed = true)}>{text.emergency}</button>
        {/if}
      </section>

    {:else if view === "presets"}
      <h1>{text.presets}</h1>
      <div class="cards">
        {#each presets as preset}
          <article class="card">
            <header><strong>{named(preset)}</strong></header>
            <p class="muted">{described(preset)}</p>
            <button onclick={() => applyPreset(preset)} disabled={Boolean(busy)}>{text.useMix}</button>
          </article>
        {/each}
      </div>

    {:else if view === "rooms"}
      <h1>{text.rooms}</h1>
      {#each sessions as item}
        <button class="room" class:active={item.id === (session?.id ?? "")} onclick={() => (sessionId = item.id)}>
          <strong>{item.name}</strong>
          <small>{roomStatus(item)}</small>
        </button>
      {/each}
      <div class="room-row">
        <input placeholder={text.roomName} bind:value={roomName} aria-label={text.roomName} />
        <button onclick={createRoom} disabled={!roomName.trim() || Boolean(busy)}>{text.createRoom}</button>
      </div>

    {:else if view === "settings"}
      <h1>{text.settings}</h1>
      {#if calibration}
        <h2>{calibration.title}</h2>
        <ul>{#each calibration.points as point}<li>{point}</li>{/each}</ul>
        <p class="muted">{calibration.reference}</p>
      {/if}

      <h2>{text.library}</h2>
      <p class="muted">{text.recordHint}</p>
      <div class="action-row">
        <label>{text.upload}<input type="file" accept="audio/*" onchange={upload} /></label>
        {#if canRecord}<button onclick={record} disabled={busy === "record"}>{text.record}</button>{/if}
      </div>

      <h2>{text.diagnostics}</h2>
      <button onclick={loadDiagnostics}>{showDiagnostics ? text.hideDiagnostics : text.showDiagnostics}</button>
      {#if showDiagnostics}<pre>{diagnostics}</pre>{/if}

      <h2>{text.about}</h2>
      <p>{text.aboutLead}</p>
      <p>{text.aboutBody}</p>
      <p class="muted">{text.aboutLocal}</p>
    {/if}
    {/if}
  </main>
</div>
