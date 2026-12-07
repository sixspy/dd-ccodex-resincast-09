const MetricDashboard = {
  props: ['tiles', 'busyBays', 'lowPails'],
  emits: ['open-pour', 'open-claim'],
  template: `
    <section>
      <div class="rc-tiles">
        <div class="rc-tile" v-for="(n, label) in tiles" :key="label"
             :class="{ 'rc-tile-shipped': label === '已出厂' }">
          <h3>{{ label }}</h3>
          <div class="num">{{ n }}</div>
        </div>
      </div>
      <p class="rc-hint" v-if="'已出厂' in tiles">已出厂只数双戳齐全的正式放行；真空格空白时该数字不得先跳。</p>
      <div class="rc-actions">
        <button class="rc-btn-primary" @click="$emit('open-pour')">开浇注</button>
        <button class="rc-btn-ghost" @click="$emit('open-claim')">占模具</button>
      </div>
      <div class="rc-card">
        <p>固化房占用：{{ busyBays }} 间 · 低余量料桶：{{ lowPails }} 桶</p>
      </div>
    </section>
  `,
};
