const InventoryDesk = {
  props: ['items'],
  template: `
    <div class="rc-card">
      <h2>树脂料桶</h2>
      <p class="rc-hint">料桶只在浇注称重时扣减；未完成的出库放行（缺戳被退回）不会让料桶再减一截。</p>
      <table class="rc-table">
        <thead><tr><th>桶号</th><th>配方</th><th>余量</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="p in items" :key="p.id">
            <td>{{ p.pail_code }}</td>
            <td>{{ p.recipe_code }}</td>
            <td>{{ p.remain_kg }} kg</td>
            <td>{{ p.status }}</td>
          </tr>
        </tbody>
      </table>
    </div>`,
};
