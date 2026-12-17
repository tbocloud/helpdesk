<template>
  <LayoutHeader>
    <template #left-header>
      <div class="flex min-w-0 flex-col truncate">
        <Breadcrumbs :items="breadcrumbs" class="breadcrumbs -ml-0.5">
          <template #prefix="{ item }">
            <Icon
              v-if="item.icon"
              :icon="item.icon"
              class="mr-1 h-4 flex items-center justify-center self-center"
            />
          </template>
        </Breadcrumbs>
        <TicketTitle @edit-subject="showSubjectDialog = true" />
      </div>
    </template>
    <template #right-header>
      <div class="flex items-center gap-2.5">
        <MultipleAvatar
          :avatars="JSON.stringify(viewers)"
          size="md"
          :hide-name="true"
        />
        <!-- Previous / next ticket; below xl the breadcrumb needs the room (Shift+< and
             Shift+> still work) -->
        <div class="hidden xl:block">
          <TicketNavigation :key="ticket?.name" />
        </div>
        <!-- Custom Actions: inline only where the header has room, else in More -->
        <div v-if="roomyHeader && normalActions.length" class="flex gap-2">
          <Button v-for="action in normalActions" size="md" v-bind="action">
            <template v-if="action.icon" #prefix>
              <FeatherIcon :name="action.icon" class="h-4 w-4" />
            </template>
          </Button>
        </div>
        <div v-if="roomyHeader && groupedWithLabelActions.length">
          <div v-for="g in groupedWithLabelActions" :key="g.label">
            <Dropdown v-slot="{ open }" :options="g.action">
              <Button size="md" :label="g.label">
                <template #suffix>
                  <FeatherIcon
                    :name="open ? 'chevron-up' : 'chevron-down'"
                    class="h-4"
                  />
                </template>
              </Button>
            </Dropdown>
          </div>
        </div>
        <!-- Status (S) -->
        <Dropdown :options="statusDropdown" placement="right">
          <template #default="{ open }">
            <Button
              ref="statusRef"
              size="md"
              :label="ticket.doc.status"
              :aria-label="__('Status: {0}. Change status', ticket.doc.status)"
              aria-keyshortcuts="s"
            >
              <template #prefix>
                <IndicatorIcon :class="statusColor" />
              </template>
              <template #suffix>
                <LucideChevronDown
                  class="size-4 transition-transform"
                  :class="open && 'rotate-180'"
                  aria-hidden="true"
                />
              </template>
            </Button>
          </template>
        </Dropdown>
        <!-- the side panel is a sheet below lg. There Details, Merge and Reply show
             only their icons (the label stays as the accessible name), so the header
             fits beside the subject -->
        <Button
          class="lg:hidden"
          size="md"
          :aria-label="__('Details')"
          :tooltip="__('Details')"
          :aria-expanded="detailsOpen"
          @click="emit('toggle-details')"
        >
          <template #icon>
            <LucidePanelRight class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <!-- Assign and Merge stay one click away; the rest of the actions are in More -->
        <div class="hidden w-40 lg:block">
          <AssignTo hide-label />
        </div>
        <Button
          v-if="showMergeOption"
          size="md"
          :label="__('Merge')"
          @click="showMergeModal = true"
        >
          <template #prefix>
            <LucideMerge class="size-4" aria-hidden="true" />
          </template>
          <span class="hidden lg:inline">{{ __("Merge") }}</span>
        </Button>
        <Button
          :variant="canResolve ? 'subtle' : 'solid'"
          size="md"
          :label="__('Reply')"
          aria-keyshortcuts="r"
          @click="openReplyBox()"
        >
          <template #prefix>
            <LucideReply class="size-4" aria-hidden="true" />
          </template>
          <span class="hidden lg:inline">{{ __("Reply") }}</span>
        </Button>
        <!-- Primary action: the ticket is done -->
        <Button
          v-if="canResolve"
          variant="solid"
          size="md"
          :label="resolveStatus.label_agent"
          @click="setStatus(resolveStatus.label_agent)"
        >
          <template #prefix>
            <LucideCircleCheck class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <!-- Secondary, core and custom actions -->
        <Dropdown :options="groupedActions" placement="right">
          <Button
            icon="lucide-more-horizontal"
            size="md"
            :aria-label="__('More actions')"
          />
        </Dropdown>
      </div>
    </template>
  </LayoutHeader>
  <TicketMergeModal
    :ticket="ticket.doc"
    v-if="showMergeModal"
    v-model="showMergeModal"
    @update="ticket.reload()"
  />
  <TicketSubjectModal v-model="showSubjectDialog" />
  <ScheduleMeetingDialog
    v-if="ticket.doc?.name && showScheduleMeeting"
    v-model:open="showScheduleMeeting"
    reference-doctype="HD Ticket"
    :reference-name="String(ticket.doc.name)"
    initial-mode="now"
    @scheduled="onMeetingScheduled"
  />
  <MoveToMessagesDialog
    v-if="moveOptions.data?.can_move"
    v-model:open="showMoveToMessages"
    :ticket="String(ticket.doc.name)"
    :options="moveOptions.data"
  />
</template>

<script setup lang="ts">
import { MultipleAvatar } from "@/components";
import LayoutHeader from "@/components/LayoutHeader.vue";
import TicketMergeModal from "@/components/ticket/TicketMergeModal.vue";
import { setupCustomizations } from "@/composables/formCustomisation";
import { useNotifyTicketUpdate } from "@/composables/realtime";
import { useShortcut } from "@/composables/shortcuts";
import { useView } from "@/composables/useView";
import { useAuthStore } from "@/stores/auth";
import { globalStore } from "@/stores/globalStore";
import { useTicketStatusStore } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import {
  ActivitiesSymbol,
  CustomizationSymbol,
  TicketSymbol,
  View,
} from "@/types";
import { HDTicketStatus } from "@/types/doctypes";
import { getIcon } from "@/utils";
import {
  Breadcrumbs,
  Button,
  call,
  createResource,
  Dropdown,
  toast,
} from "frappe-ui";
import {
  computed,
  ComputedRef,
  h,
  inject,
  onMounted,
  PropType,
  ref,
  useTemplateRef,
  watch,
  watchEffect,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { useMediaQuery } from "@vueuse/core";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideListPlus from "~icons/lucide/list-plus";
import LucideMessagesSquare from "~icons/lucide/messages-square";
import LucideVideo from "~icons/lucide/video";
import {
  meetingsChanged,
  meetingsEnabled,
} from "@/components/meetings/meetingsBus";
import ScheduleMeetingDialog from "@/components/meetings/ScheduleMeetingDialog.vue";
import { openReplyBox, showCreateTask } from "@/pages/ticket/modalStates";
import LucideMerge from "~icons/lucide/merge";
import LucidePanelRight from "~icons/lucide/panel-right";
import LucideReply from "~icons/lucide/reply";
import { IndicatorIcon } from "../icons";
import AssignTo from "./AssignTo.vue";
import MoveToMessagesDialog from "./MoveToMessagesDialog.vue";
import TicketNavigation from "./TicketNavigation.vue";
import TicketSubjectModal from "./TicketSubjectModal.vue";
import TicketTitle from "./TicketTitle.vue";
const { isAdmin } = useAuthStore();
const { $dialog } = globalStore();

defineProps({
  viewers: {
    type: Array as PropType<string[]>,
    required: true,
  },
  /** The side panel sheet is open (below lg, where it isn't inline). */
  detailsOpen: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits<{ "toggle-details": [] }>();

const route = useRoute();
const router = useRouter();
const { findView } = useView("HD Ticket");
const ticketStatusStore = useTicketStatusStore();

const ticket = inject(TicketSymbol)!;
const customizations = inject(CustomizationSymbol)!;
const activities = inject(ActivitiesSymbol)!;
const showSubjectDialog = ref(false);
const showScheduleMeeting = ref(false);
const showMoveToMessages = ref(false);

// a mail that isn't support goes to Messages; asked only for a ticket that came in by mail
const moveOptions = createResource({
  url: "helpdesk.api.messages.move_to_messages_options",
  makeParams: () => ({ ticket: String(ticket.value.doc.name) }),
});
watch(
  () => ticket.value?.doc?.email_account && ticket.value.doc.name,
  (mailTicket) => {
    moveOptions.reset();
    if (mailTicket) moveOptions.reload();
  },
  { immediate: true }
);

// the Meetings card lists it, and the internal note shows in the activity
function onMeetingScheduled() {
  meetingsChanged.value++;
  activities.value?.reload();
}

const { notifyTicketUpdate } = useNotifyTicketUpdate(ticket.value?.name);
function setStatus(status: string) {
  notifyTicketUpdate("Status", status);
  if (ticket.value.doc.status === status) return;
  ticket.value.setValue.submit(
    { status },
    {
      onSuccess() {
        activities.value.reload();
      },
    }
  );
}

// "Resolved" when the site has it, otherwise the first enabled status that stops the SLA clock
const resolveStatus = computed(() => {
  const resolved = (ticketStatusStore.statuses.data || []).filter(
    (s: HDTicketStatus) => s.enabled && s.category === "Resolved"
  );
  return (
    resolved.find((s: HDTicketStatus) => s.label_agent === "Resolved") ??
    resolved[0]
  );
});
const canResolve = computed(
  () =>
    resolveStatus.value &&
    ticket.value.doc.status_category !== "Resolved" &&
    ticket.value.doc.status !== resolveStatus.value.label_agent
);

const statusDropdown = computed(() => {
  const statuses =
    ticketStatusStore.statuses.data?.filter((s) => s.enabled) || [];
  return statuses.map((o: HDTicketStatus) => ({
    label: o.label_agent,
    value: o.label_agent,
    onClick: () => setStatus(o.label_agent),
    icon: () =>
      h(IndicatorIcon, {
        class: o.parsed_color,
      }),
  }));
});
const breadcrumbs = computed(() => {
  let items = [{ label: __("Tickets"), route: { name: "TicketsAgent" } }];
  if (route.query.view) {
    const currView: ComputedRef<View> = findView(route.query.view as string);
    if (currView) {
      items.push({
        label: currView.value?.label,
        icon: getIcon(currView.value?.icon),
        route: { name: "TicketsAgent", query: { view: currView.value?.name } },
      });
    }
  }
  items.push({
    label: `#${ticket.value.doc?.name}`,
    onClick: () => {
      showSubjectDialog.value = true;
    },
  });
  return items;
});

function updateField(fieldname: string, value: string, callback = () => {}) {
  const doc = ticket.value;
  doc.setValue.submit({
    [fieldname]: value,
  });
  callback();
}

function handleDeleteTicket() {
  $dialog({
    title: __(`Delete ticket #${ticket?.value?.name}`),
    message: __(
      "Are you sure you want to delete this ticket? This is an irreversible action and cannot be undone."
    ),
    actions: [
      {
        label: __("Delete"),
        theme: "red",
        iconLeft: "trash-2",
        variant: "solid",
        onClick({ close }) {
          call("helpdesk.api.ticket.delete_ticket", {
            name: ticket?.value?.doc.name,
          })
            .then(() => {
              toast.success(__("Ticket deleted successfully."));
              router.push({ name: "TicketsAgent" });
            })
            .catch((err: any) => {
              toast.error(err || __("Failed to delete ticket."));
            });
          close();
        },
      },
    ],
  });
}

const ticketCount = createResource({
  url: "frappe.client.get_count",
  makeParams: () => ({
    doctype: "HD Ticket",
    filters: {
      status_category: ["!=", "Resolved"],
      is_merged: 0,
    },
  }),
  auto: true,
});
const showMergeModal = ref(false);
const showMergeOption = computed(() => {
  return (
    !ticket?.value?.doc?.is_merged &&
    ["Open", "Paused"].includes(ticket?.value?.doc?.status_category) &&
    ticketCount.data > 1
  );
});
const statusColor = computed(
  () => ticketStatusStore.getStatus(ticket.value.doc.status)?.parsed_color
);

const defaultActions = computed(() => {
  let items: any[] = [
    {
      label: __("Create task"),
      icon: LucideListPlus,
      onClick: () => (showCreateTask.value = true),
    },
  ];

  if (meetingsEnabled.data) {
    items.push({
      label: __("Schedule Teams meeting"),
      icon: LucideVideo,
      onClick: () => (showScheduleMeeting.value = true),
    });
  }

  if (moveOptions.data?.can_move) {
    items.push({
      label: __("Move to Messages"),
      icon: LucideMessagesSquare,
      onClick: () => (showMoveToMessages.value = true),
    });
  }

  return [
    {
      group: __("Default actions"),
      hideLabel: true,
      items,
    },
  ];
});

const deleteAction = computed(() => {
  if (!isAdmin) return [];
  return [
    {
      group: __("Default actions"),
      hideLabel: true,
      items: [
        {
          label: __("Delete"),
          component: h(Button, {
            label: __("Delete"),
            variant: "ghost",
            iconLeft: "trash-2",
            theme: "red",
            style: "width: 100%; justify-content: flex-start;",
            onClick: handleDeleteTicket,
          }),
        },
      ],
    },
  ];
});

const actions = ref<any[]>([]);
const normalActions = computed(() => {
  return actions.value.filter((action) => !action.group);
});

const groupedWithLabelActions = computed(() => {
  let _actions = [];

  actions.value
    .filter((action) => action.buttonLabel && action.group)
    .forEach((action) => {
      let groupIndex = _actions.findIndex(
        (a) => a.label === action.buttonLabel
      );
      if (groupIndex > -1) {
        _actions[groupIndex].action.push(action);
      } else {
        _actions.push({
          label: action.buttonLabel,
          action: [action],
        });
      }
    });
  return _actions;
});

// The site's own buttons (form scripts) beside the core ones are wider than the
// header below 2xl with the nav panel open, so there they join More.
const roomyHeader = useMediaQuery("(min-width: 1536px)");
const groupedActions = computed(() => {
  let _actions = [];
  _actions = _actions.concat(defaultActions.value);
  if (!roomyHeader.value) {
    if (normalActions.value.length) {
      _actions.push({
        group: "custom",
        hideLabel: true,
        items: normalActions.value,
      });
    }
    // each labelled action is already a menu group of its own items
    for (const g of groupedWithLabelActions.value) {
      _actions.push(...g.action);
    }
  }
  _actions = _actions.concat(
    actions.value.filter((action) => action.group && !action.buttonLabel)
  );
  _actions = _actions.concat(deleteAction.value);
  return _actions;
});

const customizationCtx = computed(() => ({
  doc: ticket?.value?.doc,
  call,
  router,
  toast,
  $dialog: globalStore().$dialog,
  updateField,
  createToast: toast.create,
}));

// to manage the correct  customization context for actions, happens because of navigation between tickets using buttons
watchEffect(async () => {
  if (customizations.value?.data) {
    await setupCustomizations(
      customizations.value.data,
      customizationCtx.value
    );

    actions.value = [...(customizations.value?.data?._customActions || [])];
  }
});

const statusRef = useTemplateRef("statusRef");

onMounted(() => {
  useShortcut("s", () => {
    statusRef.value?.$el?.click();
  });
});
</script>

<style>
.breadcrumbs button {
  background-color: inherit !important;
  &:hover,
  &:focus {
    background-color: inherit !important;
  }
}
</style>
