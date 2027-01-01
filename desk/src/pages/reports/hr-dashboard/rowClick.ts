import { useRouter, type RouteLocationRaw } from "vue-router";

/** What a row that opens something looks like, wherever it is listed. */
export const ROW_CLASS = "cursor-pointer hover:bg-surface-gray-1";

/**
 * Whether a click on a row is meant for the row: not for a link or button in it, and not
 * the end of dragging over its text to copy it.
 */
export function isRowClick(event: MouseEvent) {
  return (
    !(event.target as HTMLElement).closest("a, button") &&
    !window.getSelection()?.toString()
  );
}

/**
 * Opens a row's page from a click anywhere on it, in a new tab with Cmd or Ctrl. The row
 * keeps a real link in it, for the keyboard and screen readers.
 */
export function useOpenRow() {
  const router = useRouter();
  return (event: MouseEvent, to: RouteLocationRaw | null | undefined) => {
    if (!to || !isRowClick(event)) return;
    if (event.metaKey || event.ctrlKey)
      window.open(router.resolve(to).href, "_blank", "noopener");
    else router.push(to);
  };
}
