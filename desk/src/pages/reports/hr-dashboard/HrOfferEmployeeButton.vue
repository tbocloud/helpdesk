<template>
  <!-- once the offer is accepted: make the employee from it, or open the one made -->
  <Button
    v-if="accepted && kept.data"
    size="md"
    :variant="kept.data.employee ? 'subtle' : 'solid'"
    :label="kept.data.employee ? __('Open employee') : __('Create employee')"
    @click="go"
  >
    <template #prefix>
      <LucideUserPlus class="size-4" aria-hidden="true" />
    </template>
  </Button>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, watch } from "vue";
import { useRouter } from "vue-router";
import LucideUserPlus from "~icons/lucide/user-plus";
import { recordRoute, type Doc } from "./hrRecord";
import { offerLetter } from "./hrOffer";

/** `doc`: the job offer as it is saved */
const props = defineProps<{ doc: Doc }>();

const router = useRouter();
const kept = offerLetter(props.doc.name);
const accepted = computed(
  () => Number(props.doc.docstatus) === 1 && props.doc.status === "Accepted"
);
watch(accepted, () => kept.reload());

function go() {
  router.push(
    kept.data.employee
      ? recordRoute("Employee", kept.data.employee)
      : recordRoute("Employee", "new", {
          from_doctype: "Job Offer",
          from_name: props.doc.name,
        })
  );
}
</script>
