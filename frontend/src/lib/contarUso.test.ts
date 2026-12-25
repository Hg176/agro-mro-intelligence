/** "Online agora": a aba avisa a cada 30 s só enquanto está visível. */
import { renderHook } from "@testing-library/react";

import * as uso from "@/api/uso";
import { PRESENCA_A_CADA_MS, usePresenca } from "@/lib/contarUso";

function visibilidade(estado: DocumentVisibilityState) {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => estado });
  document.dispatchEvent(new Event("visibilitychange"));
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  visibilidade("visible");
});

it("avisa ao abrir, a cada 30 s visível, para escondida e volta na hora", () => {
  vi.useFakeTimers();
  const marcar = vi.spyOn(uso, "marcarPresenca").mockImplementation(() => undefined);
  visibilidade("visible");
  const { unmount } = renderHook(() => usePresenca());
  expect(marcar).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(PRESENCA_A_CADA_MS);
  expect(marcar).toHaveBeenCalledTimes(2);
  visibilidade("hidden");
  vi.advanceTimersByTime(PRESENCA_A_CADA_MS * 3);
  expect(marcar).toHaveBeenCalledTimes(2);
  visibilidade("visible");
  expect(marcar).toHaveBeenCalledTimes(3);
  unmount();
  vi.advanceTimersByTime(PRESENCA_A_CADA_MS * 3);
  expect(marcar).toHaveBeenCalledTimes(3);
});
