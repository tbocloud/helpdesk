<template>
  <ActivityHeader :title="title" />
  <!-- an email thread (phase 39): how many emails, since when -->
  <p
    v-if="foldEmails && emails.length"
    class="mx-6 mt-1 text-p-sm text-ink-gray-6 md:mx-5"
  >
    {{
      emails.length === 1
        ? __("1 email")
        : __("{0} emails", String(emails.length))
    }}
    · {{ __("started {0}", timeAgo(emails[0].creation)) }}
  </p>
  <FadedScrollableDiv
    class="flex flex-col flex-1 overflow-y-auto"
    :mask-length="20"
  >
    <div v-if="activities.length" class="activities flex-1 h-full mt-0.5">
      <div
        v-for="(activity, i) in activities"
        :key="activity.key"
        class="activity mt-2"
        tabindex="0"
        :id="activity.key"
      >
        <!-- system events are a quiet centred line, not a message -->
        <HistoryBox
          v-if="!MESSAGE_TYPES.includes(activity.type)"
          :activity="activity"
          class="px-6 py-1 md:px-5"
        />
        <!-- single activity -->
        <div
          v-else
          class="w-full px-6 md:px-5 grid grid-cols-[30px_minmax(auto,_1fr)] gap-2 sm:gap-4"
        >
          <div
            class="relative flex justify-center after:absolute after:left-[50%] after:top-3 after:-z-10 after:border-l after:border-outline-elevation-2"
            :class="[i != activities.length - 1 && 'after:h-full']"
          >
            <div
              class="z-1 flex items-center justify-center rounded-full bg-surface-base"
              :class="[
                ['email', 'feedback'].includes(activity.type)
                  ? 'my-1 h-9 w-9'
                  : 'h-6 w-6',
              ]"
            >
              <Avatar
                v-if="activity.type === 'email' || activity.type === 'feedback'"
                size="lg"
                :label="activity.sender?.full_name"
                :image="getUser(activity.sender?.name).user_image"
                class="bg-surface-base absolute left-[0.7px]"
              />
              <Avatar
                v-else-if="activity.type === 'comment'"
                size="md"
                :label="activity.commenter"
                :image="getUser(activity.commentedBy).user_image"
                class="absolute left-[3px] top-1"
              />
              <FeatherIcon
                v-else-if="activity.type === 'call'"
                :name="
                  activity.call_type === 'Incoming'
                    ? 'phone-incoming'
                    : 'phone-outgoing'
                "
                class="text-ink-gray-5 left-[7.5px] size-4"
              />
            </div>
          </div>
          <div
            class="mb-4 flex min-w-0 flex-1"
            :class="[i == activities.length - 1 && 'mb-5']"
          >
            <!-- an older email, folded to one line: who and the first words -->
            <button
              v-if="isFolded(activity)"
              type="button"
              class="flex w-full min-w-0 items-center gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-2.5 text-left text-p-sm transition-colors hover:bg-surface-gray-1 focus-visible:outline focus-visible:outline-2"
              aria-expanded="false"
              @click="unfold(activity.key)"
            >
              <span class="shrink-0 font-semibold text-ink-gray-9">{{
                activity.sender?.full_name || __("Guest")
              }}</span>
              <span class="min-w-0 flex-1 truncate text-ink-gray-6">{{
                firstWords(activity.content)
              }}</span>
              <span class="shrink-0 text-xs text-ink-gray-5">{{
                timeAgo(activity.creation)
              }}</span>
            </button>
            <EmailArea
              v-else-if="activity.type === 'email'"
              :activity="activity"
              :show-split-option="
                !activity.isFirstEmail && ticketStatus !== 'Closed'
              "
              class="px-4 py-2"
              @reply="(e) => emit('email:reply', e)"
            />
            <CommentBox
              v-else-if="activity.type === 'comment'"
              :activity="activity"
              @update="() => emit('update')"
            />
            <CallArea
              v-else-if="activity.type === 'call'"
              :activity="activity"
            />
            <FeedbackBox
              :activity="activity"
              v-else-if="activity.type === 'feedback'"
            />
          </div>
        </div>
      </div>
    </div>
    <div
      v-else
      class="h-screen flex flex-col items-center justify-center gap-3 text-2xl-medium text-ink-gray-4"
    >
      <component :is="emptyTextIcon" class="h-7.5 w-7.5" />
      <span class="text-lg-medium text-ink-gray-8">{{ __(emptyText) }}</span>
    </div>
  </FadedScrollableDiv>
</template>

<script setup lang="ts">
import { FadedScrollableDiv } from "@/components";
import {
  ActivityIcon,
  CommentIcon,
  EmailIcon,
  PhoneIcon,
} from "@/components/icons";
import { useUserStore } from "@/stores/user";
import { TicketActivity } from "@/types";
import { __ } from "@/translation";
import { isElementInViewport, timeAgo } from "@/utils";
import { Avatar, FeatherIcon } from "frappe-ui";
import {
  PropType,
  computed,
  h,
  inject,
  nextTick,
  onMounted,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import FeedbackBox from "../ticket-agent/FeedbackBox.vue";
import CommentBox from "@/components/CommentBox.vue";
import EmailArea from "@/components/EmailArea.vue";
import HistoryBox from "@/components/HistoryBox.vue";

const props = defineProps({
  activities: {
    type: Array as PropType<TicketActivity[]>,
    required: true,
  },
  title: {
    type: String,
    required: true,
  },
  ticketStatus: {
    type: String,
    default: "",
  },
  /** the Customer tab (phase 39): older emails fold to one line */
  foldEmails: {
    type: Boolean,
    default: false,
  },
});

// the emails, oldest first; the newest, and the customer's since our last reply, stay open
const emails = computed(() =>
  props.activities.filter((a: TicketActivity) => a.type === "email")
);
const openByDefault = computed(() => {
  const list = emails.value as any[];
  const keep = new Set<string>();
  if (!list.length) return keep;
  let lastSent = -1;
  list.forEach((e, i) => {
    if (e.direction === "Sent") lastSent = i;
  });
  list.slice(lastSent + 1).forEach((e) => keep.add(String(e.key)));
  keep.add(String(list[list.length - 1].key));
  return keep;
});
const unfolded = ref(new Set<string>());
function isFolded(activity: any) {
  return (
    props.foldEmails &&
    activity.type === "email" &&
    !openByDefault.value.has(String(activity.key)) &&
    !unfolded.value.has(String(activity.key))
  );
}
function unfold(key: string) {
  unfolded.value = new Set([...unfolded.value, String(key)]);
}
// an email's first words, without what it quotes
function firstWords(content: string) {
  const doc = new DOMParser().parseFromString(content || "", "text/html");
  doc
    .querySelectorAll("blockquote, .gmail_quote, #appendonsend, style, script")
    .forEach((el) => el.remove());
  // a line break or a paragraph's end is a space between words
  doc.querySelectorAll("br").forEach((el) => el.replaceWith(" "));
  doc
    .querySelectorAll("p, div, li, tr, h1, h2, h3, h4, h5, h6")
    .forEach((el) => el.append(" "));
  const text = (doc.body.textContent || "").replace(/\s+/g, " ").trim();
  return text.length > 160 ? `${text.slice(0, 160)}…` : text;
}

const MESSAGE_TYPES = ["email", "feedback", "call", "comment"];

const emit = defineEmits(["email:reply", "update"]);

const route = useRoute();
const router = useRouter();

// a link to one email (search gives #communication-<name>) opens it, and it stays open after
// the link's hash is cleared, so scrollToHash finds and highlights it
watch(
  [() => route.hash, emails],
  ([hash]) => {
    const linked = (emails.value as any[]).find(
      (e) => hash === `#communication-${e.name}`
    );
    if (linked && !unfolded.value.has(String(linked.key))) unfold(linked.key);
  },
  { immediate: true }
);

const { getUser } = useUserStore();
const makeCall = inject<() => void>("makeCall");

const emptyText = computed(() => {
  if (props.title === "Emails") return "No email communications";
  if (props.title === "Comments") return "No comments found";
  if (props.title === "Calls") return "No calls made";

  return "No activity found";
});

const emptyTextIcon = computed(() => {
  let icon = ActivityIcon;
  if (props.title == "Emails") {
    icon = EmailIcon;
  } else if (props.title == "Comments") {
    icon = CommentIcon;
  } else if (props.title == "Calls") {
    icon = PhoneIcon;
  }
  return h(icon, { class: "text-ink-gray-4" });
});

onMounted(() => {
  nextTick(() => {
    document.querySelector(".activity")?.focus();
  });
});

function scrollToLatestActivity() {
  if (route.hash) {
    scrollToHash();
    return;
  }
  setTimeout(() => {
    let el;
    let e = document.getElementsByClassName("activity");
    el = e[e.length - 1];
    if (el && !isElementInViewport(el)) {
      el.scrollIntoViewIfNeeded();
      el.focus();
    }
  }, 500);
}
function scrollToHash() {
  const hash = route.hash;
  if (hash) {
    // Remove the # symbol
    const elementId = hash.substring(1);

    nextTick(() => {
      // Wait for activities to be rendered
      setTimeout(() => {
        const element = document.getElementById(elementId);
        if (element) {
          (element as any).scrollIntoViewIfNeeded();

          // Add highlight effect using Tailwind class
          element.classList.add("bg-surface-yellow-2");

          // Remove highlight after 2 seconds
          setTimeout(() => {
            element.classList.remove("bg-surface-yellow-2");
            router.replace({ hash: "" });
          }, 2000);
        }
      }, 1000);
    });
  }
}

watch(
  () => route.hash,
  () => {
    scrollToLatestActivity();
  }
);

watch(
  () => props.title,
  () => {
    scrollToLatestActivity();
  },
  { immediate: true }
);

defineExpose({
  scrollToLatestActivity,
});
</script>
<style scoped>
.activity:focus {
  outline: none;
}
</style>
