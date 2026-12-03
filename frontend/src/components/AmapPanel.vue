<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

/**
 * 地图面板：
 * - 有 VITE_AMAP_JS_KEY → 加载高德 JS API，真正可拖拽/缩放/点标记；
 * - 没有 → 回退到服务端渲染的静态图（同一个 Web 服务 Key，兜底可用）。
 *
 * 两条路径都画同一份点位与连线，交互上的差别只在"能不能缩放/点图"。
 */
const props = defineProps({
  points: { type: Array, default: () => [] }, // [{id,name,lng,lat}]
  routeIds: { type: Array, default: () => [] }, // 顺序，用于连线
  activeId: { type: [Number, String], default: null }
})
const emit = defineEmits(['select'])

const jsKey = import.meta.env.VITE_AMAP_JS_KEY
const securityCode = import.meta.env.VITE_AMAP_JS_SECURITY_CODE
const interactive = Boolean(jsKey)

const containerRef = ref(null)
const imgFailed = ref(false)
const ready = ref(false)
let map = null
let overlays = []

const ordered = computed(() => {
  const byId = new Map(props.points.map((p) => [String(p.id), p]))
  const orderedList = props.routeIds.map((id) => byId.get(String(id))).filter(Boolean)
  return orderedList.length ? orderedList : props.points
})

const letter = (index) => String.fromCharCode(65 + index)

const staticUrl = computed(() => {
  if (!ordered.value.length) return ''
  const pts = ordered.value.map((p) => `${p.lng},${p.lat}`).join(';')
  const labels = ordered.value.map((_, i) => letter(i)).join(',')
  const params = new URLSearchParams({
    points: pts,
    labels,
    size: '720*420',
    zoom: '10',
    draw_path: 'true'
  })
  return `/api/map/static-map?${params.toString()}`
})

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.async = true
    script.onload = resolve
    script.onerror = () => reject(new Error('高德 JS API 加载失败'))
    document.head.appendChild(script)
  })
}

async function initMap() {
  if (!interactive || !containerRef.value) return
  if (!window.AMap) {
    window._AMapSecurityConfig = { securityJsCode: securityCode || '' }
    await loadScript(`https://webapi.amap.com/maps?v=2.0&key=${jsKey}`)
  }
  map = new window.AMap.Map(containerRef.value, {
    zoom: 10,
    viewMode: '2D',
    mapStyle: 'amap://styles/whitesmoke',
    resizeEnable: true
  })
  ready.value = true
  render()
}

function render() {
  if (!map) return
  if (overlays.length) {
    map.remove(overlays)
    overlays = []
  }
  const points = ordered.value
  const path = points.map((p) => [p.lng, p.lat])

  if (path.length >= 2) {
    overlays.push(
      new window.AMap.Polyline({
        path,
        strokeColor: '#141414',
        strokeWeight: 5,
        strokeOpacity: 0.85,
        showDir: true,
        lineJoin: 'round'
      })
    )
  }

  points.forEach((p, index) => {
    const isActive = String(p.id) === String(props.activeId)
    const marker = new window.AMap.Marker({
      position: [p.lng, p.lat],
      title: p.name,
      zIndex: isActive ? 200 : 100,
      label: {
        content: `<span class="amap-label ${isActive ? 'is-active' : ''}">${letter(
          index
        )} · ${p.name}</span>`,
        direction: 'top',
        offset: new window.AMap.Pixel(0, -2)
      }
    })
    marker.on('click', () => emit('select', p.id))
    overlays.push(marker)
  })

  map.add(overlays)
  if (points.length) map.setFitView(overlays, false, [48, 48, 48, 48])
}

watch(
  () => [props.points, props.routeIds, props.activeId],
  () => {
    if (interactive && ready.value) render()
  },
  { deep: true }
)

onMounted(() => {
  if (interactive) {
    initMap().catch(() => {
      // JS API 失败（Key 类型不对/网络）时静默回退静态图
      imgFailed.value = false
    })
  }
})

onBeforeUnmount(() => {
  if (map) {
    map.destroy()
    map = null
  }
})
</script>

<template>
  <div class="map-panel">
    <div v-if="ordered.length === 0" class="placeholder">
      <span class="meta">选好学员并求解后，这里会显示地图与路线</span>
    </div>

    <template v-else>
      <div v-if="interactive" ref="containerRef" class="canvas" />

      <img
        v-else-if="!imgFailed"
        class="canvas static"
        :src="staticUrl"
        alt="学员分布与当天路线"
        loading="lazy"
        @error="imgFailed = true"
      />

      <div v-else class="placeholder">
        <span class="meta">地图加载失败，请检查 AMAP_KEY 是否有效</span>
      </div>

      <div class="chips">
        <button
          v-for="(p, i) in ordered"
          :key="p.id"
          type="button"
          class="chip"
          :class="{ active: String(p.id) === String(activeId) }"
          @click="emit('select', p.id)"
        >
          <span class="idx">{{ letter(i) }}</span>
          {{ p.name }}
        </button>
      </div>

      <p class="meta hint">
        {{
          interactive
            ? '可拖拽、缩放，点标记或下方姓名可定位学员'
            : '服务端渲染的静态地图：点下方姓名可高亮对应课程'
        }}
      </p>
    </template>
  </div>
</template>

<style scoped>
.map-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.canvas {
  width: 100%;
  height: 260px;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid var(--line);
  background: var(--surface-2);
}

.canvas.static {
  object-fit: cover;
  display: block;
}

.placeholder {
  height: 160px;
  display: grid;
  place-items: center;
  border: 1px dashed var(--line-strong);
  border-radius: 14px;
  background: var(--surface-2);
}

.chips {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  border-radius: 999px;
  padding: 5px 10px 5px 5px;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s, color 0.15s, transform 0.12s;
}

.chip:active {
  transform: scale(0.97);
}

.chip.active {
  border-color: var(--ink);
  color: var(--ink);
  background: var(--surface-2);
}

.idx {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--surface-2);
  border: 1px solid var(--line);
  font-size: 11px;
  font-weight: 600;
}

.chip.active .idx {
  background: var(--ink);
  border-color: var(--ink);
  color: #fff;
}

.hint {
  text-align: left;
}
</style>

<style>
/* 高德 marker 的 label 在组件作用域外，用全局样式 */
.amap-label {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid #d8d8d2;
  color: #141414;
  font-size: 12px;
  white-space: nowrap;
  transform: translateY(-2px);
}

.amap-label.is-active {
  background: #141414;
  border-color: #141414;
  color: #fff;
}
</style>
