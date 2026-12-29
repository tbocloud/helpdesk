<template>
  <!-- an answered job offer: how it was answered and, once accepted, the applicant's personal
       details, which fill the Employee made from it -->
  <section
    v-if="accepted || (rejected && kept.data.answer.on)"
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
    :aria-labelledby="headingId"
  >
    <h2 :id="headingId" class="text-base font-semibold text-ink-gray-9">
      {{ accepted ? __("Offer accepted") : __("Offer rejected") }}
    </h2>
    <p
      v-if="kept.data.answer.on"
      class="mt-2 flex items-start gap-2.5 text-p-sm text-ink-gray-7"
    >
      <component
        :is="accepted ? LucideCircleCheck : LucideCircleX"
        class="mt-0.5 size-4 shrink-0"
        :class="accepted ? 'text-success' : 'text-danger'"
        aria-hidden="true"
      />
      {{ answered }}
    </p>
    <div
      v-if="accepted"
      class="mt-2 flex flex-wrap items-center justify-between gap-3"
    >
      <p class="flex min-w-0 items-start gap-2.5 text-p-sm text-ink-gray-7">
        <component
          :is="details.received_on ? LucideCircleCheck : LucideClock"
          class="mt-0.5 size-4 shrink-0"
          :class="details.received_on ? 'text-success' : 'text-ink-gray-5'"
          aria-hidden="true"
        />
        <span class="min-w-0 break-words">{{ progress }}</span>
      </p>
      <div class="flex flex-wrap gap-2">
        <Button
          v-if="details.received_on"
          size="sm"
          :label="__('View details')"
          @click="router.push(recordRoute('TBO Joining Details', name))"
        />
        <Button
          v-if="!kept.data.employee"
          size="sm"
          :label="
            details.sent_on || details.received_on
              ? __('Send link again')
              : __('Send details link')
          "
          @click="sendOpen = true"
        >
          <template #prefix>
            <LucideSend class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </div>
    </div>
    <HrSendOfferDialog
      v-if="sendOpen"
      v-model:open="sendOpen"
      :name="name"
      :draft="kept.data.details_draft"
      kind="details"
      @sent="kept.reload()"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref, useId } from "vue";
import { useRouter } from "vue-router";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleX from "~icons/lucide/circle-x";
import LucideClock from "~icons/lucide/clock";
import LucideSend from "~icons/lucide/send";
import HrSendOfferDialog from "./HrSendOfferDialog.vue";
import { offerLetter, type OfferLetter } from "./hrOffer";
import { recordRoute } from "./hrRecord";

const props = defineProps<{ name: string }>();

const router = useRouter();
const headingId = `hr-offer-answer-${useId()}`;
const kept = offerLetter(props.name);
const sendOpen = ref(false);

const accepted = computed(() => kept.data?.answer.status === "Accepted");
const rejected = computed(() => kept.data?.answer.status === "Rejected");
const answered = computed(() => {
  const { on, by } = kept.data.answer;
  if (accepted.value)
    return by
      ? __("Marked accepted by {0}, {1}", by, at(on))
      : __("Accepted by the applicant, {0}", at(on));
  return by
    ? __("Marked rejected by {0}, {1}", by, at(on))
    : __("Declined by the applicant, {0}", at(on));
});
const details = computed<OfferLetter["details"]>(() => kept.data.details);
const progress = computed(() => {
  const { sent_on, sent_to, received_on } = details.value;
  if (received_on)
    return __(
      "Personal details received {0}. The new employee starts with them.",
      at(received_on)
    );
  if (sent_on)
    return __(
      "Details link sent to {0}, {1}. Not filled in yet.",
      sent_to ?? "",
      at(sent_on)
    );
  return __("Personal details not filled in yet.");
});

function at(time: string) {
  return dayjs(time).format("D MMM YYYY, HH:mm");
}
</script>
