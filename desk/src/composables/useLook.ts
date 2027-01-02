import { __ } from "@/translation";
import { computed, ref } from "vue";
import LucidePalette from "~icons/lucide/palette";

/**
 * The app's look: "paper" (paper.css, the usual one) or "old", the teal look before it
 * (theme.css alone), for whoever prefers it. Kept in this browser like the light and dark
 * theme, and put on <html data-look> so the styles follow. main.js loads this before the
 * app is drawn.
 */
export type Look = "paper" | "old";

const KEY = "look";

const look = ref<Look>(localStorage.getItem(KEY) === "old" ? "old" : "paper");

function apply(value: Look) {
  document.documentElement.setAttribute("data-look", value);
}
apply(look.value);

// another tab changed it
window.addEventListener("storage", (event) => {
  if (event.key !== KEY) return;
  look.value = event.newValue === "old" ? "old" : "paper";
  apply(look.value);
});

export function useLook() {
  const isOld = computed(() => look.value === "old");

  function setLook(value: Look) {
    look.value = value;
    localStorage.setItem(KEY, value);
    apply(value);
  }

  const menuItem = computed(() => ({
    label: isOld.value ? __("Switch to new look") : __("Switch to old look"),
    icon: LucidePalette,
    onClick: () => setLook(isOld.value ? "paper" : "old"),
  }));

  return { isOld, setLook, menuItem };
}
