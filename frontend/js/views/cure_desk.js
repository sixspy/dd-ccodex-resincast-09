const CureDesk = {
  props: ['items'],
  template: `
    <div class="rc-card">
      <h2>固化房位</h2>
      <p class="rc-hint">固化曲线走完只说明热历史——这件曾经进过房，补不上缺失的真空戳，不能充当第二枚戳。</p>
      <table class="rc-table">
        <thead><tr><th>房位</th><th>区域</th><th>探头</th><th>状态</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="b in items" :key="b.id">
            <td>{{ b.bay_code }}</td>
            <td>{{ b.zone }}</td>
            <td>{{ b.probe_ok ? '正常' : '断线' }}</td>
            <td>{{ b.status }}</td>
            <td class="rc-hint">仅热历史，非出库戳</td>
          </tr>
        </tbody>
      </table>
    </div>`,
};
