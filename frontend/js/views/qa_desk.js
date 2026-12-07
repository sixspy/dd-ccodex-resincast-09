const QaDesk = {
  props: ['items', 'gates'],
  emits: ['stamp', 'outbound'],
  template: `
    <div class="rc-card">
      <h2>硬度质检 · 出库夹双戳闸</h2>
      <p class="rc-hint">骑缝处两枚戳都要看得见：真空达标戳 + 硬度戳。真空格空白时夹子保持打开，禁止合上出厂。</p>
      <table class="rc-table">
        <thead><tr>
          <th>工单号</th><th>硬度样状态</th><th>真空达标戳</th><th>硬度戳</th>
          <th>夹子</th><th>工单状态</th><th>动作</th>
        </tr></thead>
        <tbody>
          <tr v-for="g in gates" :key="g.job_id">
            <td>{{ g.job_code }}</td>
            <td>{{ sampleResult(g.job_id) }}</td>
            <td><span :class="['rc-stamp', g.vacuum_stamp ? 'on' : 'blank']">{{ g.vacuum_stamp ? '已盖' : '空白' }}</span></td>
            <td><span :class="['rc-stamp', g.hardness_stamp ? 'on' : 'blank']">{{ g.hardness_stamp ? '已盖' : '空白' }}</span></td>
            <td><span :class="['rc-clip', g.clip_open ? 'open' : 'shut']">{{ g.clip_open ? '张开' : '合上' }}</span></td>
            <td>{{ g.status }}<span v-if="g.shipped" class="rc-shipped"> · 已出厂</span></td>
            <td>
              <template v-if="g.status === '合格待出'">
                <button class="rc-btn-ghost rc-mini" @click="$emit('stamp', { jobId: g.job_id, vacuum: true, hardness: false })">盖真空戳</button>
                <button class="rc-btn-ghost rc-mini" @click="$emit('stamp', { jobId: g.job_id, vacuum: false, hardness: true })">盖硬度戳</button>
                <button class="rc-btn-primary rc-mini" @click="$emit('outbound', g.job_id)">合夹出厂</button>
              </template>
              <span v-else class="rc-hint">—</span>
            </td>
          </tr>
          <tr v-if="!gates.length"><td colspan="7" class="rc-hint">暂无待出工单</td></tr>
        </tbody>
      </table>
    </div>`,
  methods: {
    sampleResult(jobId) {
      const s = this.items.find((x) => x.job_id === jobId);
      return s ? s.result : '无样';
    },
  },
};
