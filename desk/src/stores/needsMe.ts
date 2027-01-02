import type { LateNotices } from "@/pages/messages/waiting";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText, isCustomerPortal } from "@/utils";
import { useDebounceFn } from "@vueuse/core";
import { call, toast } from "frappe-ui";
import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";
import { globalStore } from "./globalStore";

const API = "helpdesk.api.needs_me";
// a new notice reloads it at once; this is for what ends without one (a reply was sent)
const REFRESH_MS = 120000;

export type NeedsItem = {
  id: string;
  kind: "chat" | "ticket" | "mention" | "approval" | "task";
  name: string;
  title: string;
  detail: string;
  text?: string;
  holders: { user: string; name: string }[];
  /** nobody has it: this person can take it */
  free: boolean;
  since: string | null;
  due: string | null;
  late: boolean;
  /** a chat that takes no free reply any more */
  over?: boolean;
  /** someone else's, on the list because it waited too long */
  told?: boolean;
  link: string;
  /** the unread mentions it stands for */
  notices?: string[];
};

export type NewsGroup = {
  kind: string;
  title: string;
  count: number;
  newest: string;
  latest: { name: string; text: string; link: string; creation: string }[];
};

export type NeedsMe = {
  items: NeedsItem[];
  counts: { all: number; late: number; news: number };
  news: NewsGroup[];
  notices: LateNotices | null;
};

/** What waits for this person, and their news (docs/needs-me.md): one answer for the bell's
 * count, its panel and the page. */
export const useNeedsMeStore = defineStore("needs-me", () => {
  const auth = useAuthStore();
  const { $socket } = globalStore();

  const data = ref<NeedsMe | null>(null);
  const error = ref("");
  let asked = 0;

  const count = computed(() => data.value?.counts.all || 0);

  async function load() {
    const ask = ++asked;
    try {
      const answer = (await call(`${API}.get_needs_me`)) as NeedsMe;
      if (ask !== asked) return;
      data.value = answer;
      error.value = "";
    } catch (e) {
      if (ask === asked)
        error.value = errorText(e, __("Check your connection and try again."));
    }
  }
  const loadSoon = useDebounceFn(load, 1500);

  /** Theirs from now on; false when it couldn't be taken (someone was quicker). */
  async function take(item: NeedsItem): Promise<boolean> {
    try {
      await call(`${API}.take`, { kind: item.kind, name: item.name });
      return true;
    } catch (e) {
      toast.error(errorText(e, __("Couldn't take it. Try again.")));
      return false;
    } finally {
      load();
    }
  }

  async function clearNews(group?: NewsGroup) {
    const news = data.value?.news || [];
    const until = group?.newest || news[0]?.newest;
    if (!until) return;
    try {
      await call(`${API}.clear_news`, {
        until,
        ...(group && { kind: group.kind }),
      });
    } catch (e) {
      toast.error(errorText(e, __("Couldn't clear it. Try again.")));
    }
    await load();
  }

  /** opened: their notices are read */
  async function looked(names: string[]) {
    await Promise.allSettled(
      names.map((notification) =>
        call("helpdesk.helpdesk.doctype.hd_notification.utils.clear", {
          notification,
        })
      )
    );
    load();
  }

  watch(
    () => auth.hasDeskAccess && !isCustomerPortal.value,
    (on) => on && load(),
    { immediate: true }
  );
  $socket?.on("helpdesk:new-notification", () => {
    if (!isCustomerPortal.value) loadSoon();
  });
  window.setInterval(() => {
    if (data.value && !document.hidden && !isCustomerPortal.value) load();
  }, REFRESH_MS);

  return { data, error, count, load, loadSoon, take, clearNews, looked };
});
