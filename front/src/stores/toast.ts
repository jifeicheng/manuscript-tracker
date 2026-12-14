import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useToast = defineStore('toast', () => {
  const items = ref<{ id: number; text: string }[]>([])
  let sequence = 0

  function show(text: string) {
    const id = ++sequence
    items.value = [...items.value.slice(-2), { id, text }]
    setTimeout(() => { items.value = items.value.filter(item => item.id !== id) }, 2600)
  }

  return { items, show }
})
