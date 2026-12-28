// Minimal theme store (no inline scripts, CSP-safe): "system" follows prefers-color-scheme.
import { useSyncExternalStore } from "react";

export type ThemeChoice = "system" | "light" | "dark";
const KEY = "jobbot-theme";
const media = () => window.matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();

export function getChoice(): ThemeChoice {
  const v = localStorage.getItem(KEY);
  return v === "light" || v === "dark" ? v : "system";
}
export function resolved(choice = getChoice()): "light" | "dark" {
  return choice === "system" ? (media().matches ? "dark" : "light") : choice;
}
export function applyTheme() {
  document.documentElement.classList.toggle("dark", resolved() === "dark");
  listeners.forEach((l) => l());
}
export function setChoice(c: ThemeChoice) {
  if (c === "system") localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, c);
  applyTheme();
}
export function initTheme() {
  applyTheme();
  media().addEventListener("change", applyTheme);
}
export function useTheme() {
  const theme = useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, getChoice);
  return { theme, resolvedTheme: resolved(theme), setTheme: setChoice };
}
