const plugin = require("@opencode/plugin")
const ui = require("@opencode/ui")

const { ANIMATIONS, CONFIRM, MODES, SLOTS, TTS } = require("./gui_options.js")

module.exports = plugin.defineWindow((ctx) => {
  const Http = ctx.GetService("Http")
  const Layout = ctx.GetService("Layout")
  const changed = ctx.CreateSignal()
  const SETTINGS_URL = "http://127.0.0.1:17633/api/settings"
  const selects = {
    pill_animation: "dots",
    mode: "auto",
    confirm_mode: "dangerous",
    tts_provider: "silero",
    active_provider: "opencode",
  }
  let speak = true
  let notify = true
  const state = { loading: true, saving: false, error: "", note: "" }
  const editors = {
    hotkey: ctx.CreateEditor(""),
    conversation_limit: ctx.CreateEditor("5"),
    tts_voice: ctx.CreateEditor(""),
    tts_rate: ctx.CreateEditor("0"),
    piper_path: ctx.CreateEditor(""),
    piper_model: ctx.CreateEditor(""),
  }
  const slots = Array.from({ length: SLOTS }, (_, index) => ({
    key: "slot-" + index,
    id: "",
    savedKey: false,
    visible: false,
    name: ctx.CreateEditor(""),
    model: ctx.CreateEditor(""),
    base_url: ctx.CreateEditor(""),
    api_key: ctx.CreateEditor(""),
  }))

  function errorText(error) {
    return error instanceof Error ? error.message : String(error)
  }

  function applySettings(settings) {
    if (!settings || typeof settings !== "object") throw new Error("Пустой ответ настроек")
    selects.pill_animation = settings.pill_animation || "dots"
    selects.mode = settings.mode || "auto"
    selects.confirm_mode = settings.confirm_mode || "dangerous"
    selects.tts_provider = settings.tts_provider || "silero"
    selects.active_provider = settings.active_provider || "opencode"
    speak = Boolean(settings.speak)
    notify = Boolean(settings.notify)
    editors.hotkey.SetText(String(settings.hotkey || ""))
    editors.conversation_limit.SetText(String(settings.conversation_limit ?? 5))
    editors.tts_voice.SetText(String(settings.tts_voice || ""))
    editors.tts_rate.SetText(String(settings.tts_rate ?? 0))
    editors.piper_path.SetText(String(settings.piper_path || ""))
    editors.piper_model.SetText(String(settings.piper_model || ""))
    for (const slot of slots) {
      slot.id = ""
      slot.savedKey = false
      slot.visible = false
      slot.name.SetText("")
      slot.model.SetText("")
      slot.base_url.SetText("")
      slot.api_key.SetText("")
    }
    const providers = Array.isArray(settings.providers) ? settings.providers : []
    providers.slice(0, SLOTS).forEach((provider, index) => {
      const slot = slots[index]
      slot.id = String(provider.id || "")
      slot.visible = Boolean(slot.id)
      slot.savedKey = Boolean(provider.api_key_set)
      slot.name.SetText(String(provider.name || ""))
      slot.model.SetText(String(provider.model || ""))
      slot.base_url.SetText(String(provider.base_url || ""))
    })
  }

  function httpError(res) {
    if (res && res.ok) return ""
    if (res && res.error) return String(res.error)
    if (res && res.json && res.json.error) return String(res.json.error)
    if (res && res.status) return "HTTP " + res.status
    return "Sidecar Orthogonal недоступен"
  }

  function requestSettings(method, json) {
    return Http.FetchAsync({
      url: SETTINGS_URL,
      method,
      headers: { "X-Orthogonal-Client": "opencode-gui" },
      json,
      timeout: 15,
    })
  }

  async function load() {
    state.loading = true
    state.error = ""
    state.note = ""
    changed.Fire()
    try {
      const res = await requestSettings("GET")
      const failure = httpError(res)
      if (failure) throw new Error(failure)
      applySettings(res.json && res.json.settings)
    } catch (error) {
      state.error = "Не удалось загрузить настройки: " + errorText(error)
    } finally {
      state.loading = false
      changed.Fire()
    }
  }

  async function save() {
    state.saving = true
    state.error = ""
    state.note = ""
    changed.Fire()
    const providers = []
    for (const slot of slots) {
      if (!slot.visible || !slot.id) continue
      providers.push({
        id: slot.id,
        name: slot.name.Text().trim(),
        model: slot.model.Text().trim(),
        base_url: slot.base_url.Text().trim(),
        api_key: slot.api_key.Text().trim(),
      })
    }
    const patch = {
      pill_animation: selects.pill_animation,
      hotkey: editors.hotkey.Text().trim(),
      mode: selects.mode,
      confirm_mode: selects.confirm_mode,
      conversation_limit: parseInt(editors.conversation_limit.Text(), 10) || 5,
      speak,
      notify,
      tts_provider: selects.tts_provider,
      tts_voice: editors.tts_voice.Text().trim(),
      tts_rate: parseInt(editors.tts_rate.Text(), 10) || 0,
      piper_path: editors.piper_path.Text().trim(),
      piper_model: editors.piper_model.Text().trim(),
      active_provider: selects.active_provider,
      providers,
    }
    try {
      const res = await requestSettings("POST", patch)
      const failure = httpError(res)
      if (failure) throw new Error(failure)
      applySettings(res.json && res.json.settings)
      state.note = "Сохранено — изменения применены"
    } catch (error) {
      state.error = "Ошибка сохранения: " + errorText(error)
    } finally {
      state.saving = false
      changed.Fire()
    }
  }

  function addProvider() {
    const slot = slots.find((item) => !item.visible)
    if (!slot) return
    slot.id = "provider-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6)
    slot.visible = true
    slot.savedKey = false
    slot.name.SetText("")
    slot.model.SetText("")
    slot.base_url.SetText("")
    slot.api_key.SetText("")
    changed.Fire()
  }

  function removeProvider(slot) {
    slot.visible = false
    if (selects.active_provider === slot.id) selects.active_provider = "opencode"
    slot.id = ""
    slot.savedKey = false
    slot.name.SetText("")
    slot.model.SetText("")
    slot.base_url.SetText("")
    slot.api_key.SetText("")
    changed.Fire()
  }

  function activeOptions() {
    const options = [{ value: "opencode", label: "OpenCode · модель из OpenCode" }]
    for (const slot of slots) {
      if (!slot.visible || !slot.id) continue
      const name = slot.name.Text().trim() || "Провайдер"
      const model = slot.model.Text().trim()
      options.push({ value: slot.id, label: model ? name + " · " + model : name })
    }
    if (!options.some((item) => item.value === selects.active_provider)) selects.active_provider = "opencode"
    return options
  }

  function field(editor, placeholder, width, secure) {
    return ui.field({ editor, placeholder, w: width || 240, secure: Boolean(secure) })
  }

  function row(id, title, description, control) {
    return ui.settingsRow({ id, title, description }, control)
  }

  function voiceRows(handler) {
    return [
      row(
        "orthogonal-animation",
        "Анимация пилюли",
        "Реакция на громкость микрофона и озвучки",
        ui.select({
          value: selects.pill_animation,
          options: ANIMATIONS,
          w: 240,
          onChange: handler((event) => {
            selects.pill_animation = event.value || "dots"
            changed.Fire()
          }),
        }),
      ),
      row("orthogonal-hotkey", "Хоткей записи", "Например, Ctrl+Alt+Space", field(editors.hotkey, "Ctrl+Alt+Space", 240)),
      row(
        "orthogonal-mode",
        "Режим маршрутизации",
        "Когда вопрос, а когда действие",
        ui.select({
          value: selects.mode,
          options: MODES,
          w: 260,
          onChange: handler((event) => {
            selects.mode = event.value || "auto"
            changed.Fire()
          }),
        }),
      ),
      row(
        "orthogonal-confirm",
        "Подтверждение инструментов",
        "Запрос перед опасными действиями",
        ui.select({
          value: selects.confirm_mode,
          options: CONFIRM,
          w: 220,
          onChange: handler((event) => {
            selects.confirm_mode = event.value || "dangerous"
            changed.Fire()
          }),
        }),
      ),
      row("orthogonal-memory", "Память, реплик", "Сколько последних сообщений помнить", field(editors.conversation_limit, "5", 90)),
      row(
        "orthogonal-speak",
        "Озвучивать ответы",
        "TTS через выбранного провайдера",
        ui.switch({
          checked: speak,
          onChange: handler((event) => {
            speak = Boolean(event.checked)
            changed.Fire()
          }),
        }),
      ),
      row(
        "orthogonal-notify",
        "Уведомления",
        "Windows-тосты, когда пилюля выключена",
        ui.switch({
          checked: notify,
          onChange: handler((event) => {
            notify = Boolean(event.checked)
            changed.Fire()
          }),
        }),
      ),
    ]
  }

  function providerRows(handler) {
    return [
      row(
        "orthogonal-provider",
        "Активный провайдер",
        "Внешний OpenAI-совместимый сервер используется для быстрых ответов; действия остаются за OpenCode",
        ui.select({
          value: selects.active_provider,
          options: activeOptions(),
          w: 300,
          onChange: handler((event) => {
            selects.active_provider = event.value || "opencode"
            changed.Fire()
          }),
        }),
      ),
    ]
  }

  const providerCard = require("./gui_card.js")
  function actionBar(handler) {
    const status = state.error || state.note || (state.loading ? "Загрузка…" : "")
    return ui.row({ gap: 10, align: "center", w: "full", wrap: true }, [
      ui.button({
        text: "Сохранить настройки",
        variant: "primary",
        loading: state.saving,
        onPress: handler(save),
      }),
      ui.button({
        text: "Обновить",
        variant: "ghost",
        onPress: handler(load),
      }),
      ui.button({
        text: "Добавить провайдера",
        variant: "outline",
        onPress: handler(addProvider),
      }),
      status
        ? ui.text(status, {
            size: 12,
            color: state.error ? "status-danger" : "text-weak",
            wrap: true,
          })
        : null,
    ])
  }

  function ttsRows(handler) {
    return [
      row(
        "orthogonal-tts-provider",
        "Провайдер TTS",
        "Синтез речи",
        ui.select({
          value: selects.tts_provider,
          options: TTS,
          w: 200,
          onChange: handler((event) => {
            selects.tts_provider = event.value || "silero"
            changed.Fire()
          }),
        }),
      ),
      row("orthogonal-tts-voice", "Голос SAPI", "Пусто — автоматический русский голос", field(editors.tts_voice, "Microsoft Irina Desktop", 240)),
      row("orthogonal-tts-rate", "Скорость SAPI", "От -10 до 10", field(editors.tts_rate, "0", 90)),
      row("orthogonal-piper-path", "Piper: бинарник", "Путь к piper.exe", field(editors.piper_path, "", 300)),
      row("orthogonal-piper-model", "Piper: модель", "Путь к .onnx модели", field(editors.piper_model, "", 300)),
    ]
  }

  function build(view) {
    const handler = (fn) => view.Handler(fn)
    const children = [
      ui.settingsList({ title: "Голос и пилюля" }, voiceRows(handler)),
      ui.settingsList({ title: "Провайдер ответов" }, providerRows(handler)),
    ]
    for (const slot of slots) {
      if (slot.visible) children.push(providerCard(slot, handler, { ui, row, field, removeProvider }))
    }
    children.push(actionBar(handler))
    children.push(ui.settingsList({ title: "Синтез речи" }, ttsRows(handler)))
    return ui.col({ w: "full", gap: 16 }, children)
  }

  const version = () =>
    [
      changed.Version(),
      state.loading,
      state.saving,
      state.error,
      state.note,
      JSON.stringify(selects),
      speak,
      notify,
      slots.map((slot) => (slot.visible ? slot.id + ":" + slot.savedKey : "-")).join(","),
    ].join("|")

  ctx.AddSettingsPage({
    id: "orthogonal",
    title: "Orthogonal",
    description: "Голосовой ассистент: пилюля, голос и провайдеры",
    icon: "settings-gear",
    entries: [
      { id: "orthogonal-animation", title: "Анимация пилюли", description: "line, dots, border, sonar, orb" },
      { id: "orthogonal-hotkey", title: "Хоткей записи", description: "Глобальный хоткей Orthogonal" },
      { id: "orthogonal-provider", title: "Провайдер ответов", description: "OpenCode или внешний OpenAI-совместимый провайдер" },
      { id: "orthogonal-tts-provider", title: "Провайдер TTS", description: "sapi, piper, silero, none" },
    ],
    render: (view) => view.Memo("orthogonal-settings", version(), () => build(view)),
  })
  ctx.AddCommand({
    id: "open-settings",
    title: "Orthogonal: Настройки",
    slash: { name: "orto-settings" },
    run: () => Layout.OpenSettings("orthogonal"),
  })
  task.spawn(load)
})
