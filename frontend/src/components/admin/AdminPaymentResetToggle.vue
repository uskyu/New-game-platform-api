<script setup>
import AdminPaymentPolicy from './AdminPaymentPolicy.vue'
const emit = defineEmits(['availability'])
</script>

<template>
  <AdminPaymentPolicy reset-only @availability="emit('availability', $event)" />
</template>
