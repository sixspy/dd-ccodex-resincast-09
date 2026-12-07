const JobsDesk = {
  props: ['items', 'gates'],
  template: `
    <div class="rc-card">
      <h2>浇注工单</h2>
      <p class="rc-hint">若工单显示「已出厂」而硬度页真空格仍空，即为账实分裂；单戳时「合格待出」可保留，但不得变成已出厂。</p>
      <table class="rc-table">
        <thead><tr><th>工单号</th><th>模具</th><th>配方</th><th>状态</th><th>真空戳</th><th>硬度戳</th></tr></thead>
        <tbody>
          <tr v-for="j in items" :key="j.id">
            <td>{{ j.job_code }}</td>
            <td>{{ j.mold_code }}</td>
            <td>{{ j.recipe_code }}</td>
            <td>{{ j.status }}</td>
            <template v-if="gate(j.id)">
              <td><span :class="['rc-stamp', gate(j.id).vacuum_stamp ? 'on' : 'blank']">{{ gate(j.id).vacuum_stamp ? '已盖' : '空白' }}</span></td>
              <td><span :class="['rc-stamp', gate(j.id).hardness_stamp ? 'on' : 'blank']">{{ gate(j.id).hardness_stamp ? '已盖' : '空白' }}</span></td>
            </template>
            <template v-else><td colspan="2" class="rc-hint">—</td></template>
          </tr>
        </tbody>
      </table>
    </div>`,
  methods: {
    gate(jobId) {
      return this.gates.find((g) => g.job_id === jobId);
    },
  },
};
