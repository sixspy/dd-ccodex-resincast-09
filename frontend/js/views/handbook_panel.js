const HandbookPanel = {
  props: ['sections'],
  template: `
    <div>
      <div class="rc-card rc-rule-banner">
        <h3>出库双戳铁律</h3>
        <p>出库夹合上之前要用手摸到两枚凸起的戳——真空达标戳与硬度戳，摸到一枚就退回。
          须知里的出厂口诀不能代替真空戳；固化曲线只说明这件曾经进过房，也不能充当第二枚戳。
          真空格空白时夹子保持打开，报表「已出厂」不得先涨，料桶不为未完成的放行减一截。</p>
      </div>
      <div class="rc-card" v-for="s in sections" :key="s.id">
        <h3>{{ s.title }}</h3><p>{{ s.body }}</p>
      </div>
    </div>`,
};
