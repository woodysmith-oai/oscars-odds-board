const DATA_URL = './data/oscars-2026.json';
const charts = [];

const state = {
  data: null,
  query: '',
};

const dom = {
  grid: document.getElementById('marketGrid'),
  search: document.getElementById('searchInput'),
  nav: document.getElementById('categoryNav'),
  dataTimestamp: document.getElementById('dataTimestamp'),
  dataCoverage: document.getElementById('dataCoverage'),
  template: document.getElementById('categoryTemplate'),
};

const palette = [
  '#0a6cae',
  '#df7c11',
  '#1d9350',
  '#aa3a76',
  '#7a5cf0',
  '#d2493d',
  '#3f7580',
  '#4d5668',
  '#088a9f',
  '#c77022',
  '#2f8f76',
  '#5f4db5',
];
const DEFAULT_NOMINATIONS_ANNOUNCED = '2026-01-22';

const numberFmt = new Intl.NumberFormat('en-US');
const shortDateFmt = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
});

function cents(value) {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return '--';
  }
  return `${value}%`;
}

function formatDate(dateLike) {
  if (!dateLike) return '--';
  const date = new Date(dateLike);
  if (Number.isNaN(date.getTime())) return '--';
  return shortDateFmt.format(date);
}

function formatGeneratedAt(dateLike) {
  if (!dateLike) return 'Data timestamp unavailable';
  const date = new Date(dateLike);
  if (Number.isNaN(date.getTime())) return 'Data timestamp unavailable';
  return `Updated ${date.toLocaleString()}`;
}

function marketSparkline(history) {
  if (!Array.isArray(history) || history.length < 2) {
    return '<span class="mono">--</span>';
  }

  const width = 108;
  const height = 30;
  const min = 0;
  const max = 100;

  const points = history
    .map((point, index) => {
      const x = (index / (history.length - 1)) * width;
      const y = height - ((point.price - min) / (max - min)) * height;
      return `${x.toFixed(1)},${Math.max(0, Math.min(height, y)).toFixed(1)}`;
    })
    .join(' ');

  return `
    <svg class="spark" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true">
      <polyline points="${points}" fill="none" stroke="#0a6cae" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
  `;
}

function resolveMarketPrice(market) {
  const candidates = [market.lastPrice, market.yesBid, market.yesAsk, market.noBid];
  for (const value of candidates) {
    if (typeof value === 'number' && !Number.isNaN(value)) {
      return Math.max(0, Math.min(100, value));
    }
  }
  return 50;
}

function getCategoryTimeWindow(category) {
  const nominationTs = new Date(
    category.nominationsAnnounced || DEFAULT_NOMINATIONS_ANNOUNCED,
  ).getTime();
  const showTimestamps = (category.shows || [])
    .map((show) => new Date(show.date).getTime())
    .filter((ts) => Number.isFinite(ts));

  let minTs = Number.POSITIVE_INFINITY;
  let maxTs = Number.NEGATIVE_INFINITY;
  for (const market of category.markets) {
    for (const point of market.history || []) {
      if (typeof point.ts === 'number' && Number.isFinite(point.ts)) {
        minTs = Math.min(minTs, point.ts);
        maxTs = Math.max(maxTs, point.ts);
      }
    }
  }

  const nowTs = Date.now();
  if (!Number.isFinite(minTs) || !Number.isFinite(maxTs)) {
    const anchor = Number.isFinite(nominationTs) ? nominationTs : nowTs;
    return {
      startTs: anchor - 60 * 24 * 60 * 60 * 1000,
      endTs: Math.max(nowTs, anchor + 60 * 24 * 60 * 60 * 1000),
    };
  }

  if (Number.isFinite(nominationTs)) {
    minTs = Math.min(minTs, nominationTs - 12 * 60 * 60 * 1000);
    maxTs = Math.max(maxTs, nominationTs + 12 * 60 * 60 * 1000);
  }
  for (const showTs of showTimestamps) {
    minTs = Math.min(minTs, showTs - 12 * 60 * 60 * 1000);
    maxTs = Math.max(maxTs, showTs + 12 * 60 * 60 * 1000);
  }

  if (minTs === maxTs) {
    return {
      startTs: minTs - 24 * 60 * 60 * 1000,
      endTs: maxTs + 24 * 60 * 60 * 1000,
    };
  }

  return { startTs: minTs, endTs: maxTs };
}

function getRenderableHistory(market, timeWindow) {
  const cleaned = (market.history || [])
    .filter((point) => typeof point.ts === 'number' && typeof point.price === 'number')
    .sort((a, b) => a.ts - b.ts);

  if (cleaned.length >= 2) {
    return cleaned;
  }

  const fallbackPrice = resolveMarketPrice(market);
  if (cleaned.length === 1) {
    const anchorTs = cleaned[0].ts;
    return [
      { ts: Math.min(timeWindow.startTs, anchorTs - 12 * 60 * 60 * 1000), price: fallbackPrice },
      { ts: Math.max(timeWindow.endTs, anchorTs + 12 * 60 * 60 * 1000), price: fallbackPrice },
    ];
  }

  return [
    { ts: timeWindow.startTs, price: fallbackPrice },
    { ts: timeWindow.endTs, price: fallbackPrice },
  ];
}

function categoryMatchesQuery(category, query) {
  if (!query) return true;
  const lower = query.toLowerCase();
  if (`${category.name}`.toLowerCase().includes(lower)) {
    return true;
  }
  return category.markets.some((market) =>
    `${market.name}`.toLowerCase().includes(lower),
  );
}

function categoryDomId(category) {
  return `category-${category.id || category.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;
}

function renderCategoryNav(categories) {
  dom.nav.innerHTML = '';
  const fragment = document.createDocumentFragment();

  for (const category of categories) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'category-nav-btn';
    button.dataset.target = categoryDomId(category);
    button.textContent = category.name;
    button.addEventListener('click', () => {
      const target = document.getElementById(button.dataset.target);
      if (!target) return;
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    fragment.appendChild(button);
  }

  dom.nav.appendChild(fragment);
}

function refreshNavActiveState() {
  const buttons = [...dom.nav.querySelectorAll('.category-nav-btn')];
  if (!buttons.length) return;

  const viewportAnchor = 180;
  let activeId = buttons[0].dataset.target;
  for (const button of buttons) {
    const section = document.getElementById(button.dataset.target);
    if (!section) continue;
    const box = section.getBoundingClientRect();
    if (box.top <= viewportAnchor) {
      activeId = button.dataset.target;
    } else {
      break;
    }
  }

  for (const button of buttons) {
    button.classList.toggle('is-active', button.dataset.target === activeId);
  }
}

function disposeCharts() {
  while (charts.length) {
    const chart = charts.pop();
    chart.dispose();
  }
}

function buildCategoryChart(category, target) {
  const chart = echarts.init(target);
  charts.push(chart);
  const timeWindow = getCategoryTimeWindow(category);

  const hasMarkets = category.markets.length > 0;
  const series = category.markets.map((market, index) => {
    const lineColor = palette[index % palette.length];
    return {
      name: market.name,
      type: 'line',
      symbol: 'circle',
      showSymbol: true,
      showAllSymbol: 'auto',
      symbolSize: 5,
      smooth: false,
      lineStyle: {
        width: 2,
        color: lineColor,
      },
      itemStyle: {
        color: lineColor,
        borderColor: lineColor,
        borderWidth: 1,
      },
      emphasis: {
        focus: 'series',
      },
      data: getRenderableHistory(market, timeWindow).map((point) => [point.ts, point.price]),
    };
  });

  if (!hasMarkets) {
    series.push({
      name: 'No market data',
      type: 'line',
      showSymbol: false,
      silent: true,
      lineStyle: {
        width: 2,
        type: 'dashed',
        color: '#b4c0c5',
      },
      data: [
        [timeWindow.startTs, 0],
        [timeWindow.endTs, 0],
      ],
      tooltip: {
        show: false,
      },
    });
  }

  if (series.length) {
    const nominationDate = category.nominationsAnnounced || DEFAULT_NOMINATIONS_ANNOUNCED;
    const nominationTs = new Date(nominationDate).getTime();
    const showMarkers = (category.shows || [])
      .slice()
      .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime())
      .map((show, index) => ({
        name: `${show.short} ${formatDate(show.date)}`,
        xAxis: new Date(show.date).getTime(),
        lineStyle: {
          type: 'dashed',
          color: '#7d8e93',
          width: 1.4,
        },
        label: {
          show: true,
          position: 'insideEndTop',
          offset: [0, -6 - (index % 3) * 16],
          color: '#11323d',
          fontSize: 10,
          fontWeight: 700,
          backgroundColor: 'rgba(255,255,255,0.96)',
          borderColor: '#9db8c2',
          borderWidth: 1,
          borderRadius: 4,
          padding: [2, 5],
          formatter: `${show.short} ${formatDate(show.date)}`,
        },
      }));

    const nominationMarker = Number.isNaN(nominationTs)
      ? []
      : [{
          name: 'Nominations',
          xAxis: nominationTs,
          lineStyle: {
            type: 'solid',
            color: '#101617',
            width: 3,
          },
          label: {
            show: true,
            position: 'insideEndTop',
            offset: [0, -4],
            color: '#ffffff',
            fontSize: 11,
            fontWeight: 700,
            backgroundColor: '#101617',
            borderColor: '#101617',
            borderWidth: 1,
            borderRadius: 4,
            padding: [3, 6],
            formatter: `Nominations ${formatDate(nominationDate)}`,
          },
        }];

    series[0].markLine = {
      symbol: ['none', 'none'],
      silent: true,
      lineStyle: {
        type: 'dashed',
        color: '#7d8e93',
        width: 1.2,
      },
      label: {
        show: true,
        position: 'insideEndTop',
      },
      data: [...nominationMarker, ...showMarkers],
    };
  }

  chart.setOption({
    animation: false,
    grid: {
      left: 42,
      right: 22,
      top: 72,
      bottom: 76,
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: {
        type: 'cross',
      },
      valueFormatter(value) {
        return `${value}%`;
      },
    },
      legend: {
      type: 'scroll',
      top: 6,
      show: hasMarkets,
      textStyle: {
        fontFamily: 'IBM Plex Mono',
        fontSize: 11,
      },
    },
    xAxis: {
      type: 'time',
      min: timeWindow.startTs,
      max: timeWindow.endTs,
      axisLabel: {
        formatter(value) {
          return formatDate(value);
        },
      },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: {
        formatter(value) {
          return `${value}%`;
        },
      },
      splitLine: {
        lineStyle: {
          color: '#e8efec',
        },
      },
    },
    dataZoom: [
      {
        type: 'inside',
        xAxisIndex: 0,
        filterMode: 'none',
        zoomOnMouseWheel: true,
        moveOnMouseMove: true,
        moveOnMouseWheel: false,
      },
      {
        type: 'slider',
        xAxisIndex: 0,
        filterMode: 'none',
        height: 18,
        bottom: 16,
        borderColor: '#c8d8d2',
        backgroundColor: '#edf4f1',
        fillerColor: 'rgba(10,108,174,0.2)',
        handleStyle: {
          color: '#0a6cae',
          borderColor: '#0a6cae',
        },
      },
    ],
    series,
  });
}

function render() {
  disposeCharts();
  dom.grid.innerHTML = '';

  const categories = state.data.categories.filter((category) =>
    categoryMatchesQuery(category, state.query),
  );

  if (!categories.length) {
    dom.grid.innerHTML = '<p class="empty">No categories match your filter.</p>';
    dom.nav.innerHTML = '';
    return;
  }

  renderCategoryNav(categories);

  categories.forEach((category, cardIndex) => {
    const node = dom.template.content.firstElementChild.cloneNode(true);
    node.id = categoryDomId(category);
    node.style.setProperty('--stagger', `${Math.min(cardIndex * 45, 420)}ms`);
    node.querySelector('.category-name').textContent = category.name;
    const hasMarkets = category.markets.length > 0;
    node.querySelector('.category-sub').textContent = hasMarkets
      ? `${category.markets.length} active nominee markets`
      : 'No active winner market listed right now';
    node.querySelector('.category-stats').textContent = hasMarkets ? 'Live odds' : 'Awaiting market';

    const pillRow = node.querySelector('.award-pill-row');
    const nominationDate = category.nominationsAnnounced || DEFAULT_NOMINATIONS_ANNOUNCED;
    const nominationPill = document.createElement('span');
    nominationPill.className = 'award-pill award-pill--nom';
    nominationPill.textContent = `Nominations (${formatDate(nominationDate)})`;
    pillRow.appendChild(nominationPill);

    for (const show of category.shows) {
      const pill = document.createElement('span');
      pill.className = 'award-pill';
      pill.textContent = `${show.short} (${formatDate(show.date)})`;
      pillRow.appendChild(pill);
    }

    const tbody = node.querySelector('tbody');
    const categoryTimeWindow = getCategoryTimeWindow(category);
    if (!hasMarkets) {
      const tr = document.createElement('tr');
      tr.innerHTML = '<td colspan="7" class="mono">No nominee markets available for this category yet.</td>';
      tbody.appendChild(tr);
    }
    for (const market of category.markets) {
      const renderableHistory = getRenderableHistory(market, categoryTimeWindow);
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>
          <span class="market-name">${market.name}</span>
        </td>
        <td class="mono">${cents(market.yesBid)}</td>
        <td class="mono">${cents(market.noBid)}</td>
        <td class="mono">${cents(market.lastPrice)}</td>
        <td class="mono">${numberFmt.format(market.volume24h)}</td>
        <td class="mono">${numberFmt.format(market.volume)}</td>
        <td>${marketSparkline(renderableHistory)}</td>
      `;
      tbody.appendChild(tr);
    }

    dom.grid.appendChild(node);
    const chartWrap = node.querySelector('.chart-wrap');
    buildCategoryChart(category, chartWrap);
  });

  refreshNavActiveState();
}

async function loadData() {
  const response = await fetch(DATA_URL, { cache: 'no-store' });
  if (!response.ok) {
    throw new Error(`Unable to load ${DATA_URL} (${response.status})`);
  }
  const payload = await response.json();
  state.data = payload;

  dom.dataTimestamp.textContent = formatGeneratedAt(payload.generatedAt);
  dom.dataCoverage.textContent = `${payload.categories.length} categories, ${payload.categories.reduce((sum, c) => sum + c.markets.length, 0)} markets`;

  render();
}

function renderLoadError(error) {
  console.error(error);
  dom.dataTimestamp.textContent = 'Failed to load data';
  dom.dataCoverage.textContent = 'Run: python3 ./scripts/sync-kalshi-oscars.py';
  dom.grid.innerHTML = `
    <p class="empty">
      Could not load <code>${DATA_URL}</code>.<br/>
      Run <code>python3 ./scripts/sync-kalshi-oscars.py</code> and refresh.
    </p>
  `;
}

dom.search.addEventListener('input', (event) => {
  state.query = event.target.value.trim();
  if (state.data) {
    render();
  }
});

window.addEventListener('resize', () => {
  for (const chart of charts) {
    chart.resize();
  }
});

window.addEventListener('scroll', refreshNavActiveState, { passive: true });

loadData().catch(renderLoadError);
