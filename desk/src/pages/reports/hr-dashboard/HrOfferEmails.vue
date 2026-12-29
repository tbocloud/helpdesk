<template>
  <!-- the emails a job offer went in, or its appointment letter, each with the letter as it was
       sent -->
  <section
    v-if="emails.length"
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
    :aria-labelledby="headingId"
  >
    <h2 :id="headingId" class="text-base font-semibold text-ink-gray-9">
      {{ __("Sent to the applicant") }}
    </h2>
    <ul role="list" class="mt-2 divide-y divide-outline-gray-1">
      <li
        v-for="email in emails"
        :key="email.sent_on"
        class="flex flex-wrap items-center justify-between gap-3 py-3 last:pb-0"
      >
        <div class="flex min-w-0 items-start gap-2.5">
          <LucideMailCheck
            class="mt-0.5 size-4 shrink-0 text-success"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <p class="break-words text-p-sm font-medium text-ink-gray-9">
              {{ email.sent_to }}
            </p>
            <p class="text-p-sm text-ink-gray-6">
              {{
                __(
                  "{0} by {1}",
                  dayjs(email.sent_on).format("D MMM YYYY, HH:mm"),
                  email.sent_by
                )
              }}
            </p>
            <p class="break-words text-p-sm text-ink-gray-7">
              {{ email.subject }}
            </p>
          </div>
        </div>
        <Button
          size="sm"
          :label="appointment ? __('View sent letter') : __('View sent offer')"
          :link="
            fileLink(
              email.file_url,
              appointment ? `${name}-appointment.pdf` : `${name}.pdf`
            )
          "
        >
          <template #prefix>
            <LucideFileText class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, useId } from "vue";
import LucideFileText from "~icons/lucide/file-text";
import LucideMailCheck from "~icons/lucide/mail-check";
import { fileLink } from "./hrRecord";
import { offerLetter, type OfferEmail } from "./hrOffer";

const props = defineProps<{
  name: string;
  /** the appointment letter's emails, shown in place of the offer's */
  appointment?: OfferEmail[];
}>();

const headingId = `hr-offer-emails-${useId()}`;
const kept = props.appointment ? null : offerLetter(props.name);
const emails = computed<OfferEmail[]>(
  () => props.appointment ?? kept?.data?.emails ?? []
);
</script>
