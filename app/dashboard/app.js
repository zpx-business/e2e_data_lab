const DEBOUNCE_MS = 300;

const state = {
  cities: [],
  selectedCities: [],
  tariffs: [],
  startYear: 2023,
  endYear: 2026,
  month: '',
  simKwh: 500000,
  simMonth: 7,
  simTariff: '',
  latestSummary: null,
  latestTrend: null,
  latestCost: null,
  costView: 'amount',
  costLog: false,
  charts: {},
};

function $(id) {
  return document.getElementById(id);
}

function formatKwh(value) {
  const abs = Math.abs(value);
  if (abs >= 100000000) {
    return (value / 100000000).toLocaleString('zh-Hant-TW', { maximumFractionDigits: 2 }) + ' 億';
  }
  if (abs >= 10000) {
    return (value / 10000).toLocaleString('zh-Hant-TW', { maximumFractionDigits: 2 }) + ' 萬';
  }
  return value.toLocaleString('zh-Hant-TW', { maximumFractionDigits: 2 });
}

function formatMoney(value) {
  return Math.round(value).toLocaleString('zh-Hant-TW') + ' 元';
}

const APP_BASE = new URL('.', window.location.href).pathname;

async function json(path) {
  const cleanPath = path.replace(/^\/+/, '');
  const res = await fetch(APP_BASE + cleanPath);
  if (!res.ok) {
    throw new Error(res.status + ' ' + res.statusText);
  }
  return res.json();
}

function showError(message) {
  const box = $('errorBox');
  box.textContent = '錯誤：' + message;
  box.hidden = false;
}

function hideError() {
  $('errorBox').hidden = true;
}

function setLoading(loading) {
  $('loadingBox').hidden = !loading;
}

function renderChart(id, type, data, options) {
  // Chart.js instances persist across re-renders, so destroy the old one first.
  if (state.charts[id]) {
    state.charts[id].destroy();
  }
  state.charts[id] = new Chart(document.getElementById(id).getContext('2d'), {
    type: type,
    data: data,
    options: Object.assign(
      { responsive: true, maintainAspectRatio: false },
      options,
    ),
  });
}

function showChart(id, hasData) {
  document.getElementById(id).hidden = !hasData;
  document.getElementById('empty-' + id.replace(/^chart-/, '')).hidden = hasData;
}

const CITY_COLORS = ['#2563eb', '#dc2626', '#16a34a'];
function colorFor(index) {
  return CITY_COLORS[index % CITY_COLORS.length];
}

function renderAnnual(items) {
  if (!items || items.length === 0) {
    showChart('chart-annual', false);
    return;
  }
  showChart('chart-annual', true);
  renderChart('chart-annual', 'bar', {
    labels: items.map(function (i) { return i.city; }),
    datasets: [{
      label: '總用電量 (kWh)',
      data: items.map(function (i) { return i.total_kwh; }),
      backgroundColor: '#2563eb',
    }],
  }, {
    plugins: { title: { display: true, text: '年度總用電量（按城市）' } },
    scales: { y: { beginAtZero: true, title: { display: true, text: 'kWh' } } },
  });
}

function renderTrend(series) {
  if (!series || series.length === 0) {
    showChart('chart-trend', false);
    return;
  }
  showChart('chart-trend', true);
  const labels = series[0].points.map(function (p) { return p.label; });
  renderChart('chart-trend', 'line', {
    labels: labels,
    datasets: series.map(function (s, i) {
      return {
        label: s.city,
        data: s.points.map(function (p) { return p.value; }),
        borderColor: colorFor(i),
        backgroundColor: colorFor(i),
        fill: false,
        tension: 0.2,
        pointRadius: 3,
        borderWidth: 2,
      };
    }),
  }, {
    plugins: { title: { display: true, text: '月度用電趨勢（各城市）' } },
    scales: {
      x: { title: { display: true, text: '年月' } },
      y: { beginAtZero: true, title: { display: true, text: 'kWh' } },
    },
  });
}

function renderShare(items) {
  if (!items || items.length === 0) {
    showChart('chart-share', false);
    return;
  }
  showChart('chart-share', true);
  renderChart('chart-share', 'doughnut', {
    labels: items.map(function (i) { return i.city; }),
    datasets: [{
      data: items.map(function (i) { return i.share_pct; }),
      backgroundColor: items.map(function (_, i) { return colorFor(i); }),
    }],
  }, {
    plugins: { title: { display: true, text: '城市用電占比（所選期間）' } },
  });
}

function renderYoy(items) {
  if (!items || items.length === 0) {
    showChart('chart-yoy', false);
    return;
  }
  showChart('chart-yoy', true);
  renderChart('chart-yoy', 'bar', {
    labels: items.map(function (i) { return i.city; }),
    datasets: [{
      label: '年增率 (%)',
      data: items.map(function (i) { return i.yoy_pct == null ? null : i.yoy_pct; }),
      backgroundColor: '#2563eb',
    }],
  }, {
    plugins: { title: { display: true, text: '年增率（各城市）' } },
    scales: { y: { title: { display: true, text: '百分點' } } },
  });
}

function renderWeather(usageSeries, weatherSeries) {
  if (!usageSeries || usageSeries.length === 0 || !weatherSeries || weatherSeries.length === 0) {
    showChart('chart-weather', false);
    return;
  }
  const city = usageSeries[0].city;
  const u = usageSeries.find(function (s) { return s.city === city; });
  const w = weatherSeries.find(function (s) { return s.city === city; });
  if (!u || !w) {
    showChart('chart-weather', false);
    return;
  }
  showChart('chart-weather', true);
  const tempByLabel = new Map(w.points.map(function (p) { return [p.label, p.avg_temp_c]; }));
  const labels = u.points.map(function (p) { return p.label; });
  renderChart('chart-weather', 'line', {
    labels: labels,
    datasets: [
      {
        label: city + ' 用電量 (kWh)',
        data: u.points.map(function (p) { return p.value; }),
        yAxisID: 'y',
        borderColor: '#2563eb',
        backgroundColor: '#2563eb',
        fill: false,
        tension: 0.2,
        pointRadius: 3,
        borderWidth: 2,
      },
      {
        label: city + ' 月均溫 (C)',
        data: labels.map(function (l) { return tempByLabel.get(l) == null ? null : tempByLabel.get(l); }),
        yAxisID: 'y1',
        borderColor: '#dc2626',
        backgroundColor: '#dc2626',
        fill: false,
        tension: 0.2,
        pointRadius: 3,
        borderWidth: 2,
      },
    ],
  }, {
    plugins: { title: { display: true, text: '用電量與月均溫（雙軸）' } },
    scales: {
      y: { position: 'left', beginAtZero: true, title: { display: true, text: 'kWh' } },
      y1: { position: 'right', grid: { drawOnChartArea: false }, title: { display: true, text: '攝氏度' } },
    },
  });
}

function tierRangeText(b) {
  const upper = b.max_kwh == null ? '以上' : b.max_kwh.toLocaleString('zh-Hant-TW');
  return b.min_kwh.toLocaleString('zh-Hant-TW') + ' ~ ' + upper;
}

function renderCostTable(breakdown, totalCost) {
  const body = $('costTableBody');
  if (!body) return;
  if (!breakdown || breakdown.length === 0) {
    body.innerHTML = '<tr><td colspan="5" class="cost-table-empty">無資料</td></tr>';
    return;
  }
  body.innerHTML = breakdown.map(function (b) {
    const pct = totalCost > 0 ? (b.cost / totalCost * 100) : 0;
    return '<tr>' +
      '<td>第 ' + b.tier_no + ' 級</td>' +
      '<td>' + tierRangeText(b) + '<div class="cost-sub">本級 ' + Number(b.kwh_in_tier).toLocaleString('zh-Hant-TW') + ' kWh</div></td>' +
      '<td>' + Number(b.rate_per_kwh).toLocaleString('zh-Hant-TW', { maximumFractionDigits: 4 }) + '</td>' +
      '<td>' + Math.round(Number(b.cost)).toLocaleString('zh-Hant-TW') + '</td>' +
      '<td>' + pct.toLocaleString('zh-Hant-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%</td>' +
    '</tr>';
  }).join('');
}

function renderCost(breakdown) {
  const totalCost = (breakdown || []).reduce(function (sum, b) { return sum + (Number(b.cost) || 0); }, 0);
  renderCostTable(breakdown, totalCost);

  if (!breakdown || breakdown.length === 0) {
    showChart('chart-cost', false);
    return;
  }
  showChart('chart-cost', true);

  const isPercent = state.costView === 'percent';
  const useLog = !isPercent && !!state.costLog;
  const labels = breakdown.map(function (b) { return '第 ' + b.tier_no + ' 級'; });
  const values = breakdown.map(function (b) {
    if (isPercent) return totalCost > 0 ? (b.cost / totalCost * 100) : 0;
    return Number(b.cost) || 0;
  });
  const colors = breakdown.map(function (_, i) { return colorFor(i); });

  const xTitle = isPercent ? '占比 (%)' : (useLog ? '電費（元，對數刻度）' : '電費（元）');
  const valueLabel = isPercent ? '占比' : '電費';

  renderChart('chart-cost', 'bar', {
    labels: labels,
    datasets: [{
      label: valueLabel,
      data: values,
      backgroundColor: colors,
      borderColor: colors,
      borderWidth: 1,
    }],
  }, {
    indexAxis: 'y',
    plugins: {
      legend: { display: false },
      title: { display: true, text: isPercent ? '各級距電費占比' : '各級距電費（級距明細）' },
      tooltip: {
        callbacks: {
          label: function (ctx) {
            const b = breakdown[ctx.dataIndex];
            const pct = totalCost > 0 ? (b.cost / totalCost * 100) : 0;
            if (isPercent) {
              return '占比 ' + pct.toLocaleString('zh-Hant-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%（' + formatMoney(b.cost) + '）';
            }
            return '電費 ' + formatMoney(b.cost) + '（' + pct.toLocaleString('zh-Hant-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%）';
          },
        },
      },
    },
    scales: {
      x: isPercent
        ? { beginAtZero: true, max: 100, title: { display: true, text: xTitle }, ticks: { callback: function (v) { return v + '%'; } } }
        : (useLog
          ? { type: 'logarithmic', min: 1, title: { display: true, text: xTitle }, ticks: { callback: function (v) { const n = Number(v); if ([1, 10, 100, 1000, 10000, 100000, 1000000, 10000000].indexOf(n) === -1 && n >= 100) return ''; return n.toLocaleString('zh-Hant-TW'); } } }
          : { beginAtZero: true, title: { display: true, text: xTitle }, ticks: { callback: function (v) { return Number(v).toLocaleString('zh-Hant-TW'); } } }),
      y: { title: { display: true, text: '級距' } },
    },
  });
}

function updateKpis(cost) {
  // 期間總量取自趨勢序列，跨所有選取月份；summary 只涵蓋單一年度。
  const trend = state.latestTrend;
  let totals = [];
  if (trend && trend.series) {
    totals = trend.series.map(function (s) {
      return {
        city: s.city,
        total: s.points.reduce(function (sum, p) { return sum + p.value; }, 0),
      };
    });
  }
  const total = totals.reduce(function (sum, item) { return sum + item.total; }, 0);
  $('kpiTotal').textContent = formatKwh(total);
  if (totals.length > 0) {
    const top = totals.reduce(function (a, b) { return a.total >= b.total ? a : b; });
    $('kpiTopCity').textContent = top.city + '（' + formatKwh(top.total) + '）';
  } else {
    $('kpiTopCity').textContent = '-';
  }
  if (cost) {
    $('kpiCost').textContent = formatMoney(cost.total_cost);
    $('kpiUnitPrice').textContent = cost.effective_unit_price.toLocaleString('zh-Hant-TW', { maximumFractionDigits: 2 }) + ' 元/kWh';
    $('costDisclaimer').textContent = cost.disclaimer || '';
    $('simResult').textContent =
      '試算結果（' + cost.tariff_version + '，' + (cost.season === 'summer' ? '夏月' : '非夏月') + '）：總電費 ' + formatMoney(cost.total_cost) +
      '，平均單位電價 ' + cost.effective_unit_price.toLocaleString('zh-Hant-TW', { maximumFractionDigits: 2 }) + ' 元/kWh，輸入為假設月用電量情境';
  } else {
    $('kpiCost').textContent = '-';
    $('kpiUnitPrice').textContent = '-';
  }
}

async function loadEnergy() {
  hideError();
  setLoading(true);
  try {
    const cityParam = state.selectedCities.join(',');
    const start = state.startYear + '-01';
    const end = state.endYear + '-12';
    const trendUrl = '/energy/trend?' + new URLSearchParams({ city: cityParam, start: start, end: end });
    const weatherUrl = '/energy/weather?' + new URLSearchParams({ city: cityParam, start: start, end: end });
    const summaryUrl = '/energy/summary?' + new URLSearchParams({ year: state.endYear });
    const compareParams = { year: state.endYear };
    if (state.month) {
      compareParams.month = state.month;
    }
    const compareUrl = '/energy/compare?' + new URLSearchParams(compareParams);

    const results = await Promise.allSettled([
      json(trendUrl),
      json(weatherUrl),
      json(summaryUrl),
      json(compareUrl),
    ]);
    const trend = results[0].status === 'fulfilled' ? results[0].value : null;
    const weather = results[1].status === 'fulfilled' ? results[1].value : null;
    const summary = results[2].status === 'fulfilled' ? results[2].value : null;
    const compare = results[3].status === 'fulfilled' ? results[3].value : null;

    if (!trend && !weather && !summary && !compare) {
      throw new Error('所有資料端點均失敗');
    }

    state.latestSummary = summary;
    state.latestTrend = trend;
    renderAnnual(summary ? summary.items : null);
    renderTrend(trend ? trend.series : null);
    renderShare(compare ? compare.items : null);
    renderYoy(compare ? compare.items : null);
    renderWeather(trend ? trend.series : null, weather ? weather.series : null);
    updateKpis(state.latestCost);
  } catch (err) {
    showError(err.message);
  } finally {
    setLoading(false);
  }
}

async function calcCost() {
  try {
    const costParams = { monthly_kwh: state.simKwh, month: state.simMonth };
    if (state.simTariff) {
      costParams.tariff_version = state.simTariff;
    }
    const cost = await json('/energy/cost?' + new URLSearchParams(costParams));
    state.latestCost = cost;
    renderCost(cost.breakdown);
    updateKpis(cost);
  } catch (err) {
    showError(err.message);
  }
}

function debounce(fn, ms) {
  // 只在輸入停止後再送出查詢，避免每次按鍵都呼叫 API。
  var timer;
  return function () {
    var self = this;
    var args = arguments;
    clearTimeout(timer);
    timer = setTimeout(function () { fn.apply(self, args); }, ms);
  };
}

function renderCityCheckboxes() {
  var container = $('cityChecks');
  container.innerHTML = '';
  state.cities.forEach(function (c, i) {
    var checked = state.selectedCities.indexOf(c.name) >= 0;
    var label = document.createElement('label');
    label.className = 'checkbox-label';
    var input = document.createElement('input');
    input.type = 'checkbox';
    input.name = 'city';
    input.value = c.name;
    input.checked = checked;
    var text = document.createTextNode(c.name);
    label.appendChild(input);
    label.appendChild(text);
    container.appendChild(label);
  });
}

function renderYearSelects() {
  [2023, 2024, 2025, 2026].forEach(function (y) {
    var o1 = document.createElement('option');
    o1.value = y;
    o1.textContent = y;
    if (y === state.startYear) o1.selected = true;
    $('startYear').appendChild(o1);
    var o2 = document.createElement('option');
    o2.value = y;
    o2.textContent = y;
    if (y === state.endYear) o2.selected = true;
    $('endYear').appendChild(o2);
  });
}

function renderMonthSelect(id) {
  var select = $(id);
  if (id === 'month') {
    var all = document.createElement('option');
    all.value = '';
    all.textContent = '全部';
    select.appendChild(all);
  }
  for (var m = 1; m <= 12; m++) {
    var o = document.createElement('option');
    o.value = m;
    o.textContent = m;
    if ((id === 'month' && String(state.month) === String(m)) || (id === 'simMonth' && state.simMonth === m)) {
      o.selected = true;
    }
    select.appendChild(o);
  }
}

function renderTariffSelect() {
  var select = $('simTariff');
  select.innerHTML = '';
  state.tariffs.forEach(function (v) {
    var o = document.createElement('option');
    o.value = v.version;
    o.textContent = v.name + '（' + v.effective_from + '）';
    if (o.value === state.simTariff) o.selected = true;
    select.appendChild(o);
  });
  if (state.tariffs.length > 0 && !state.simTariff) {
    state.simTariff = state.tariffs[state.tariffs.length - 1].version;
    select.value = state.simTariff;
  }
}

function renderFilters() {
  renderCityCheckboxes();
  renderYearSelects();
  renderMonthSelect('month');
  renderTariffSelect();
}

function bindFilters() {
  var debouncedLoad = debounce(loadEnergy, DEBOUNCE_MS);
  var debouncedCost = debounce(calcCost, DEBOUNCE_MS);

  $('cityChecks').addEventListener('change', function () {
    var inputs = $('cityChecks').querySelectorAll('input[type=checkbox]');
    state.selectedCities = Array.prototype.filter.call(inputs, function (i) { return i.checked; }).map(function (i) { return i.value; });
    debouncedLoad();
  });
  $('startYear').addEventListener('change', function () {
    state.startYear = parseInt(this.value, 10) || state.startYear;
    debouncedLoad();
  });
  $('endYear').addEventListener('change', function () {
    state.endYear = parseInt(this.value, 10) || state.endYear;
    debouncedLoad();
  });
  $('month').addEventListener('change', function () {
    state.month = this.value;
    debouncedLoad();
  });
  $('simKwh').addEventListener('input', function () {
    state.simKwh = parseFloat(this.value) || 0;
    debouncedCost();
  });
  $('simMonth').addEventListener('change', function () {
    state.simMonth = parseInt(this.value, 10) || 7;
    debouncedCost();
  });
  $('simTariff').addEventListener('change', function () {
    state.simTariff = this.value;
    debouncedCost();
  });
  var costViewEl = $('costView');
  if (costViewEl) {
    costViewEl.addEventListener('change', function () {
      state.costView = this.value;
      if (state.latestCost) renderCost(state.latestCost.breakdown);
    });
  }
  var costLogEl = $('costLog');
  if (costLogEl) {
    costLogEl.addEventListener('change', function () {
      state.costLog = !!this.checked;
      if (state.latestCost) renderCost(state.latestCost.breakdown);
    });
  }
  $('simCalc').addEventListener('click', calcCost);
}

async function init() {
  try {
    var loaded = await Promise.all([json('/meta/cities'), json('/meta/tariffs')]);
    state.cities = loaded[0].cities;
    state.tariffs = loaded[1].versions;
    state.selectedCities = state.cities.map(function (c) { return c.name; });
    renderFilters();
    bindFilters();
    await loadEnergy();
    calcCost();
  } catch (err) {
    showError(err.message);
  }
}

init();
