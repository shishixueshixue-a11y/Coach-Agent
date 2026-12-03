<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { api } from '../api/client'

/**
 * 地图面板：
 * - 有 VITE_AMAP_JS_KEY → 加载高德 JS API，真正可拖拽/缩放/点标记；
 * - 没有 → 回退到服务端渲染的静态图（同一个 Web 服务 Key，兜底可用）。
 *
 * 两条路径画的是**同一条真实驾车路线**：静态图由后端把折线揉进 paths，
 * 交互图由前端拿 /api/map/route 的折线自己画，所以看起来完全一致。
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
const imgLoading = ref(true)
const ready = ref(false)
const routePath = ref([]) // 真实驾车折线 [[lng,lat],...]
const routeInfo = ref(null) // {distance_m, duration_minutes}
let map = null
let overlays = []
let routeSeq = 0

const ordered = computed(() => {
  const byId = new Map(props.points.map((p) => [String(p.id), p]))
  const orderedList = props.routeIds.map((id) => byId.get(String(id))).filter(Boolean)
  return orderedList.length ? orderedList : props.points
})

const letter = (index) => String.fromCharCode(65 + index)

// 画线用：家（教练出发地）→ 学员1 → 学员2 → … → 最后一名学员。
// 收工后不再规划返程：那一段既不接单也不产生通勤约束，画出来只会让图看着像在绕圈。
const mapPoints = computed(() => {
  const list = ordered.value
  if (!list.length) return []
  if (!props.routeIds.length) return list // "全部"视图：points 本身已含出发地
  const depot = props.points.find((p) => String(p.id) === 'depot')
  if (!depot || list.some((p) => String(p.id) === 'depot')) return list
  // 高德静态图最多 10 个点：超了就从最后一名学员开始截断
  return [depot, ...list].slice(0, 10)
})

// 出发地标"家"，学员按 A/B/C 顺序编号
const mapLabels = computed(() => {
  let seq = 0
  return mapPoints.value.map((p) => (String(p.id) === 'depot' ? '家' : letter(seq++)))
})

const staticUrl = computed(() => {
  if (!mapPoints.value.length) return ''
  const pts = mapPoints.value.map((p) => `${p.lng},${p.lat}`).join(';')
  const params = new URLSearchParams({
    points: pts,
    labels: mapLabels.value.join(','),
    size: '640*360',
    zoom: '10',
    draw_path: 'true',
    // route = 服务端逐段规划后按真实道路画线，不再是两点直线
    mode: 'route'
  })
  return `/api/map/static-map?${params.toString()}`
})

const routeSummary = computed(() => {
  const info = routeInfo.value
  if (!info) return ''
  const km = (info.distance_m / 1000).toFixed(1)
  // 两个"分钟"的口径不同，必须写清楚：这里是纯驾车时间，卡片里的"总通勤"每段还加了 10 分钟缓冲
  return `从家出发 ${km} km · 驾车约 ${info.duration_minutes} 分钟（不含返程与缓冲）`
})

function onImgError() {
  imgFailed.value = true
  imgLoading.value = false
}

async function loadRoute() {
  const pts = mapPoints.value
  if (pts.length < 2) {
    routePath.value = []
    routeInfo.value = null
    return
  }
  const seq = ++routeSeq
  try {
    const { data } = await api.post('/map/route', {
      points: pts.map((p) => [p.lng, p.lat])
    })
    if (seq !== routeSeq) return
    routePath.value = data.polyline
    routeInfo.value = data
  } catch {
    // 路径规划失败不该挡住页面：退回直线连线，至少能看到点的相对位置
    if (seq !== routeSeq) return
    routePath.value = pts.map((p) => [p.lng, p.lat])
    routeInfo.value = null
  }
  if (map) render()
}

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
  const points = mapPoints.value
  const straight = points.map((p) => [p.lng, p.lat])
  const path = routePath.value.length >= 2 ? routePath.value : straight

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
    const isDepot = String(p.id) === 'depot'
    const text = isDepot ? '家 · 出发地' : `${mapLabels.value[index]} · ${p.name}`
    const marker = new window.AMap.Marker({
      position: [p.lng, p.lat],
      title: text,
      zIndex: isActive ? 200 : 100,
      label: {
        content: `<span class="amap-label ${isActive ? 'is-active' : ''} ${isDepot ? 'is-depot' : ''}">${text}</span>`,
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

// 换一天/换方案时 URL 变了，图片要重新拉，先把骨架屏亮出来
watch(staticUrl, () => {
  imgLoading.value = true
  imgFailed.value = false
})

watch(
  () => [props.points, props.routeIds],
  () => {
    if (interactive) loadRoute()
  },
  { deep: true }
)

// 高亮切换不需要重算路线，重画图层就行
watch(
  () => props.activeId,
  () => {
    if (interactive && ready.value) render()
  }
)

onMounted(() => {
  if (interactive) {
    initMap()
      .then(() => loadRoute())
      .catch(() => {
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

      <div v-else class="frame">
        <img
          v-if="!imgFailed"
          class="canvas static"
          :src="staticUrl"
          alt="学员分布与当天路线"
          loading="lazy"
          @load="imgLoading = false"
          @error="onImgError"
        />
        <div v-if="imgLoading && !imgFailed" class="canvas skeleton">
          <span class="meta">正在规划路线…</span>
        </div>
        <div v-if="imgFailed" class="placeholder">
          <span class="meta">地图加载失败，请检查 AMAP_KEY 是否有效</span>
        </div>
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
          routeSummary
            ? routeSummary
            : interactive
              ? '可拖拽、缩放，点标记或下方姓名可定位学员'
              : '从家出发，到当天最后一名学员为止（不含返程），沿真实道路绘制'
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

/* 静态图要等服务端逐段规划 + 高德出图，首屏 2~3 秒，用骨架屏占位 */
.frame {
  position: relative;
}

.skeleton {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: linear-gradient(100deg, var(--surface-2) 30%, #efefea 50%, var(--surface-2) 70%);
  background-size: 200% 100%;
  animation: shimmer 1.4s linear infinite;
  pointer-events: none;
}

@keyframes shimmer {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: -200% 0;
  }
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

/* 出发地（教练家）：和学员标记区分开 */
.amap-label.is-depot {
  border-style: dashed;
  color: #55554f;
}
</style>
