export async function enterCode(page, dialect, value, label) {
  const container = page.locator('[data-floem-editor="'+dialect+'"]');
  const field = label ? container.locator("textarea.inputarea").and(page.getByRole("textbox",{name:new RegExp("^"+label)}))
    : container.locator("textarea.inputarea");
  await field.focus();
  if (await page.locator(".suggest-widget.visible").isVisible()) await page.keyboard.press("Escape");
  await page.keyboard.press("Control+a");
  await page.keyboard.press("Backspace");
  await page.keyboard.insertText(value);
}
export async function suggestions(page, label) {
  await page.keyboard.press("Control+Space");
  await page.locator(".suggest-widget.visible .monaco-list-row").filter({hasText:label}).first().waitFor();
  await page.keyboard.press("Escape");
}
