<script setup lang="ts">
import { t } from '../i18n'
import { BookOpen, LayoutGrid, LogOut, Mail, Monitor, Moon, Settings, Sun, UsersRound } from 'lucide-vue-next'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '../stores/auth'
import { useSync } from '../stores/sync'
import { useTheme } from '../stores/theme'
import LanguageSwitcher from './LanguageSwitcher.vue'
import SegmentedControl from './SegmentedControl.vue'
import SyncProgress from './SyncProgress.vue'

const auth = useAuth()
const sync = useSync()
const theme = useTheme()
const route = useRoute()
const router = useRouter()
const scrolled = ref(false)
const links = computed(() => [
  { id: '/', label: t('common.overview'), icon: LayoutGrid },
  { id: '/accounts', label: t('common.accounts'), icon: UsersRound },
  { id: '/email', label: t('common.email'), icon: Mail },
  { id: '/settings', label: t('common.settings'), icon: Settings },
])
const section = computed(() => route.name === 'submission' ? '/' : route.path)

function trackScroll() {
  scrolled.value = window.scrollY > 2
}

function logout() {
  auth.clear()
  void router.replace('/login')
}

onMounted(() => {
  sync.startPolling()
  trackScroll()
  window.addEventListener('scroll', trackScroll, { passive: true })
})
onUnmounted(() => {
  sync.stopPolling()
  window.removeEventListener('scroll', trackScroll)
})
</script>

<template>
  <header class="app-header glass" :class="{ scrolled }">
    <div class="shell header-content">
      <RouterLink to="/" class="brand" :aria-label="t('common.home')">
        <BookOpen :size="20" :stroke-width="1.7" aria-hidden="true" />{{ t('common.brand') }}
      </RouterLink>
      <SegmentedControl class="desktop-nav glass" :model-value="section" :options="links" :label="t('common.nav')" links />
      <div class="header-tools">
        <LanguageSwitcher />
        <button class="btn btn-icon" type="button" :aria-label="t('common.theme') + theme.label"
          :title="t('common.switchTheme', { name: theme.label })" @click="theme.cycle">
          <Monitor v-if="theme.mode === 'system'" :size="18" />
          <Moon v-else-if="theme.mode === 'dark'" :size="18" />
          <Sun v-else :size="18" />
        </button>
        <span class="admin-chip" :title="auth.user?.email">{{ auth.user?.username }}</span>
        <button type="button" class="btn btn-icon" :aria-label="t('common.logout')" :title="t('common.logout')" @click="logout"><LogOut :size="17" /></button>
      </div>
    </div>
  </header>
  <nav class="mobile-nav glass" :aria-label="t('common.mobile')">
    <RouterLink v-for="item in links" :key="item.id" :to="item.id" :aria-current="section === item.id ? 'page' : undefined">
      <component :is="item.icon" :size="19" aria-hidden="true" /><span>{{ item.id === '/accounts' ? t('common.shortAccounts') : item.id === '/email' ? t('common.shortEmail') : item.label }}</span>
    </RouterLink>
  </nav>
  <SyncProgress />
  <main class="shell workspace">
    <RouterView v-slot="{ Component }"><component :is="Component" :key="route.path" /></RouterView>
  </main>
</template>
