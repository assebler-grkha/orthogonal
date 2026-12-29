module.exports = function providerCard(slot, handler, deps) {
  const { ui, row, field, removeProvider } = deps
    return ui.settingsList({ title: "Провайдер" }, [
      row("orthogonal-provider-name", "Название", "Например, OmniRoute", field(slot.name, "OmniRoute", 240)),
      row("orthogonal-provider-model", "Модель", "Идентификатор модели у провайдера", field(slot.model, "например, gpt-4o-mini", 240)),
      row("orthogonal-provider-url", "Base URL", "Адрес OpenAI-совместимого API, например http://server/v1", field(slot.base_url, "http://server/v1", 300)),
      row(
        "orthogonal-provider-key",
        "API ключ",
        slot.savedKey ? "Ключ сохранён — оставьте пустым, чтобы не менять" : "Необязательно",
        field(slot.api_key, slot.savedKey ? "ключ сохранён" : "API ключ", 240, true),
      ),
      row(
        "orthogonal-provider-delete",
        "Удалить провайдера",
        "Убрать из списка",
        ui.button({
          text: "Удалить",
          variant: "danger",
          onPress: handler(() => removeProvider(slot)),
        }),
      ),
    ])
  }
