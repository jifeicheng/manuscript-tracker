<script setup lang="ts">
import { Check } from 'lucide-vue-next'
import { useToast } from '../stores/toast'
const toast = useToast()
</script>

<template>
  <Teleport to="body">
    <div class="toast-host" role="status" aria-live="polite" aria-relevant="additions">
      <TransitionGroup name="toast">
        <div v-for="item in toast.items" :key="item.id" class="toast glass">
          <Check :size="16" class="success-text shrink-0" aria-hidden="true" />
          <span>{{ item.text }}</span>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>
