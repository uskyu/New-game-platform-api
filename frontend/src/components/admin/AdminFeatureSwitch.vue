<script setup>
defineProps({
  label: { type: String, required: true },
  enabled: { type: Boolean, required: true },
  disabled: Boolean,
  pending: Boolean,
})
defineEmits(['change'])
</script>

<template>
  <button
    type="button" role="switch" :aria-checked="enabled" :aria-label="label"
    :disabled="disabled || pending"
    class="flex min-h-[44px] shrink-0 items-center gap-2 rounded-button text-xs font-medium disabled:opacity-50"
    @click="$emit('change', !enabled)"
  >
    <span :class="enabled ? 'text-primary' : 'text-ink-2'">{{ pending ? '保存中' : enabled ? '已开启' : '已关闭' }}</span>
    <span class="flex h-6 w-11 items-center rounded-full p-0.5 transition-colors" :class="enabled ? 'bg-primary' : 'bg-line-2'">
      <span class="h-5 w-5 rounded-full bg-white shadow-sm transition-transform" :class="{ 'translate-x-5': enabled }"></span>
    </span>
  </button>
</template>
