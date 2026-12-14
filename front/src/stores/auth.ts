import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, TOKEN_KEY } from '../api'
import type { Session, User } from '../types'

export const useAuth = defineStore('auth', () => {
  const initialized = ref<boolean | null>(null)
  const token = ref(localStorage.getItem(TOKEN_KEY))
  const user = ref<User | null>(null)

  async function setupStatus() {
    initialized.value = (await api<{ initialized: boolean }>('/setup/status', { public: true })).initialized
  }

  function accept(session: Session) {
    token.value = session.token
    user.value = session.user
    initialized.value = true
    localStorage.setItem(TOKEN_KEY, session.token)
  }

  function clear() {
    token.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
  }

  async function restore() {
    if (token.value && !user.value) user.value = await api<User>('/auth/me')
  }

  return { initialized, token, user, setupStatus, accept, clear, restore }
})
