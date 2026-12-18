/* 拆书画骨 · 视图交互
 *
 * 页面只读合并后的数据对象，不读图片里的文字。数据来源有两种形态：
 *   - 内嵌：window.ATLAS_DATA 一次给全；
 *   - 按域：window.ATLAS_LAZY 为真，域数据在 atlas-web/<域>.js 里，用到才加载。
 * 两种形态走同一套渲染，差别只在「取域」这一步。
 */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ 常量 */

  var TYPE_NAME = { character: '人物', org: '势力', item: '器物', creature: '生灵' };
  var REL_CN = {
    kinship: '亲缘', marriage: '婚配', romance: '情愫', service: '隶属',
    mentorship: '师承', conflict: '敌对', alliance: '结盟', social: '交往',
    trade: '交易', other: '其他'
  };
  var REL_STYLE = {
    kinship: '#8A7254', marriage: '#A93828', romance: '#B4546A', service: '#6E8E96',
    mentorship: '#5E7F5A', conflict: '#7A2E22', alliance: '#4F6F8A', social: '#8B7E6E',
    trade: '#9C7B3E', other: '#9A9186'
  };
  var STATUS_META = {
    planted: { text: '已埋', cls: 'warn' },
    paid: { text: '已回收', cls: 'good' },
    overdue: { text: '已超期', cls: 'bad' },
    dropped: { text: '已废弃', cls: '' }
  };
  var EMOTION_COLOR = {
    '爽': '#B4546A', '压抑': '#5C5145', '紧张': '#A93828',
    '温情': '#5E7F5A', '悲': '#4F6F8A', '平': '#8B7E6E'
  };
  var STAGE_COLORS = ['#A66A45', '#6E8E96', '#5E7F5A', '#8A7254', '#7A6A8A', '#9C7B3E'];

  var PALETTE = {
    ink: '#3B332A', accent: '#A66A45', seal: '#A93828',
    paper: '#E8DCC5', water: '#6E8E96', route: '#8A7254'
  };

  /* 视图所需域是固定表；搜索首次使用时加载全部域。 */
  var VIEW_DOMAINS = {
    home: [], graph: ['entities', 'relations'], wiki: ['entities', 'places', 'concepts'],
    geo: ['entities', 'places'], map: ['entities', 'places', 'spatial'],
    power: ['entities', 'relations', 'places', 'spatial'], rhythm: ['chapters'],
    realms: ['entities', 'relations'], foreshadow: ['foreshadows', 'entities', 'chapters'],
    anomalies: ['entities', 'relations', 'places', 'foreshadows']
  };
  var ALL_DOMAINS = ['chapters', 'entities', 'relations', 'places', 'concepts',
                     'foreshadows', 'realms', 'families', 'spatial'];

  var SAFETY_MODES = ['safe', 'strict', 'raw'];
  var SAFETY_LABEL = { safe: '安全档', strict: '严格档', raw: '原文档' };

  /* ------------------------------------------------------------------ 工具 */

  function $(id) { return document.getElementById(id); }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) { while (node && node.firstChild) node.removeChild(node.firstChild); }

  function esc(text) {
    return String(text === null || text === undefined ? '' : text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function asInt(value, fallback) {
    if (typeof value === 'boolean') return fallback;
    if (typeof value === 'number' && isFinite(value)) return Math.trunc(value);
    if (typeof value === 'string') {
      var parsed = parseInt(value.trim(), 10);
      return isNaN(parsed) ? fallback : parsed;
    }
    return fallback;
  }

  function chapterOf(item, field) {
    var value = asInt(item && item[field], 0);
    return value || 0;
  }

  function coordChapter(evidence) {
    var raw = (evidence && typeof evidence === 'object') ? evidence.coordinate : evidence;
    var match = /^ch(\d+)/.exec(String(raw || ''));
    return match ? parseInt(match[1], 10) : null;
  }

  function groupBy(list, keyOf) {
    var out = {};
    (list || []).forEach(function (item) {
      var key = keyOf(item);
      if (key === undefined || key === null) return;
      (out[key] = out[key] || []).push(item);
    });
    return out;
  }

  function sortedBy(list, keyOf) {
    return (list || []).slice().sort(function (a, b) {
      var x = keyOf(a), y = keyOf(b);
      if (x === y) return 0;
      return x < y ? -1 : 1;
    });
  }

  /* 确定性伪随机：同一份数据每次摆放一致，刷新不跳位。 */
  function seeded(seed) {
    var state = (seed >>> 0) || 1;
    return function () {
      state = (state * 1664525 + 1013904223) >>> 0;
      return state / 4294967296;
    };
  }

  /* ------------------------------------------------------------------ 数据 */

  var LAZY = !!window.ATLAS_LAZY;
  var SOURCE = window.ATLAS_DATA || {};
  var loadedDomains = {};
  var pendingScripts = {};

  function domainAvailable(name) {
    if (!LAZY) return true;
    if (name === 'spatial') {
      return loadedDomains.spatial_relations !== undefined || !!window.ATLAS_SLICES;
    }
    return loadedDomains[name] !== undefined;
  }

  function applySlices() {
    var slices = window.ATLAS_SLICES || {};
    Object.keys(slices).forEach(function (name) {
      if (name === 'spatial') {
        SOURCE.spatial_relations = slices.spatial.spatial_relations || [];
        SOURCE.map_layout = slices.spatial.map_layout || null;
      } else {
        SOURCE[name] = slices[name];
      }
      loadedDomains[name] = true;
    });
  }

  function loadDomain(name) {
    if (!LAZY || domainAvailable(name)) return Promise.resolve();
    if (pendingScripts[name]) return pendingScripts[name];
    pendingScripts[name] = new Promise(function (resolve, reject) {
      var script = document.createElement('script');
      script.src = './atlas-web/' + name + '.js';
      script.onload = function () { applySlices(); resolve(); };
      script.onerror = function () { reject(new Error('域数据加载失败：' + name)); };
      document.head.appendChild(script);
    });
    return pendingScripts[name];
  }

  function ensureDomains(names) {
    return Promise.all((names || []).map(loadDomain));
  }

  /* 合并后数据的当前视图：按阅读进度与文字档投影。 */
  var D = {};
  var FULL = {};
  var CUTOFF = 1;
  var CHAPTER_MAX = 1;
  var ANALYZED = 1;
  var TOTAL_CHAPTERS = 0;
  var SAFETY = 'safe';
  var CURRENT_VIEW = 'home';
  var INDEX = {};

  function silenceThreshold(span) {
    return Math.max(50, Math.round(span * 0.15));
  }

  /* ---- 文本安全：优先按章文本，其次安全文本，老数据只有全书视角时标记 ---- */

  function textAt(item, field, cutoff) {
    var byChapter = item[field + '_by_ch'];
    if (byChapter && typeof byChapter === 'object') {
      var best = null, bestCh = -1;
      Object.keys(byChapter).forEach(function (key) {
        var chapter = asInt(key, null);
        if (chapter === null) chapter = parseInt(String(key).trim(), 10);
        if (isNaN(chapter)) return;
        if (chapter > 0 && chapter <= cutoff && chapter > bestCh) {
          bestCh = chapter; best = byChapter[key];
        }
      });
      if (best !== null) return { value: best, state: 'safe' };
    }
    if (item[field + '_safe'] !== undefined && item[field + '_safe'] !== null) {
      return { value: item[field + '_safe'], state: 'safe' };
    }
    if (field in item) return { value: item[field], state: 'unbounded' };
    return { value: null, state: 'safe' };
  }

  function applyTextPolicy(item, cutoff, redact) {
    if (!redact) return item;
    var out = JSON.parse(JSON.stringify(item));
    if (item._structure_only) {
      out.desc = ''; out.attrs = {};
      ['desc', 'attrs', 'lore'].forEach(function (field) {
        delete out[field + '_safe']; delete out[field + '_by_ch'];
      });
      delete out.lore;
      out._text_safety = { desc: 'hidden', attrs: 'hidden' };
      return out;
    }
    var flags = {};
    ['desc', 'attrs'].forEach(function (field) {
      var picked = textAt(item, field, cutoff);
      var state = picked.state;
      if (state === 'unbounded' && redact === 'strict') {
        out[field] = field === 'desc' ? '' : {};
        state = 'hidden';
      } else if (picked.value !== null) {
        out[field] = picked.value;
      }
      flags[field] = state;
      var byChapter = item[field + '_by_ch'];
      if (byChapter && typeof byChapter === 'object') {
        var kept = {};
        Object.keys(byChapter).forEach(function (key) {
          if (asInt(key, 0) <= cutoff) kept[key] = byChapter[key];
        });
        out[field + '_by_ch'] = kept;
      }
    });
    out._text_safety = flags;

    var loreByCh = item.lore_by_ch;
    if (loreByCh && typeof loreByCh === 'object') {
      var keptLore = {};
      Object.keys(loreByCh).forEach(function (key) {
        if (asInt(key, 0) <= cutoff) keptLore[key] = loreByCh[key];
      });
      out.lore_by_ch = keptLore;
    }
    if (Array.isArray(item.lore)) {
      out.lore = item.lore.filter(function (entry) {
        if (!entry || typeof entry !== 'object') return true;
        if (entry.ch === null || entry.ch === undefined) return true;
        return (asInt(entry.ch, 0) || 0) <= cutoff;
      });
    }
    return out;
  }

  function closeAncestors(source, visible, cutoff, redact, extra) {
    var byId = {};
    (source || []).forEach(function (item) { byId[item.id] = item; });
    var out = visible.slice();
    var ids = {};
    out.forEach(function (item) { ids[item.id] = true; });
    visible.forEach(function (start) {
      var current = start, seen = {};
      seen[start.id] = true;
      while (current.parent && !ids[current.parent]) {
        var parentId = current.parent;
        if (seen[parentId]) break;
        seen[parentId] = true;
        var ancestor = byId[parentId];
        if (!ancestor) break;
        var stub = applyTextPolicy(
          Object.assign({}, ancestor, { _structure_only: true }), cutoff, redact);
        if (extra) extra(stub);
        out.push(stub);
        ids[parentId] = true;
        current = stub;
      }
    });
    return out;
  }

  function cutRelation(relation, cutoff) {
    var evidence = relation.evidence;
    if (!Array.isArray(evidence) || !evidence.length) return relation;
    var kept = evidence.filter(function (item) {
      var chapter = coordChapter(item);
      return chapter === null || chapter <= cutoff;
    });
    if (!kept.length) return null;
    return Object.assign({}, relation, { evidence: kept });
  }

  function foreshadowStatus(item, live, limit) {
    if (item.status === 'dropped') return 'dropped';
    if (item.payoff_ch && item.payoff_ch !== item.plant_ch) return 'paid';
    var last = asInt(item.last_mention_ch, 0) || asInt(item.plant_ch, 0) || 0;
    return (live - last > limit) ? 'overdue' : 'planted';
  }

  function cutMapLayout(layout, visiblePlaces, cutoff, visibleEntities) {
    var out = JSON.parse(JSON.stringify(layout));
    out.nodes = (out.nodes || []).filter(function (node) {
      return visiblePlaces[node.place];
    });
    var regionIds = {};
    out.regions = (out.regions || []).filter(function (region) {
      if (region.layer && !visiblePlaces[region.layer]) return false;
      if (region.id) regionIds[region.id] = true;
      return true;
    });
    out.routes = (out.routes || []).filter(function (route) {
      return visiblePlaces[route.s] && visiblePlaces[route.t];
    });
    if (out.terrain && typeof out.terrain === 'object') {
      var keeps = function (item) {
        return !item.region || regionIds[item.region];
      };
      out.terrain = {
        ridges: (out.terrain.ridges || []).filter(keeps),
        rivers: (out.terrain.rivers || []).filter(keeps),
        lakes: (out.terrain.lakes || []).filter(keeps),
        islets: out.terrain.islets || []
      };
    }
    if (out.atlas && typeof out.atlas === 'object') {
      out.atlas.stamps = (out.atlas.stamps || []).filter(function (stamp) {
        if (stamp.attach && !visiblePlaces[stamp.attach]) return false;
        if (stamp.layer && !visiblePlaces[stamp.layer]) return false;
        return true;
      });
      if (out.atlas.markers && typeof out.atlas.markers === 'object') {
        var markers = {};
        Object.keys(out.atlas.markers).forEach(function (key) {
          if (visiblePlaces[key]) markers[key] = out.atlas.markers[key];
        });
        out.atlas.markers = markers;
      }
    }
    if (Array.isArray(out.political_regions)) {
      out.political_regions = out.political_regions.filter(function (region) {
        if (!region || typeof region !== 'object') return false;
        if (!(visibleEntities || {})[region.org]) return false;
        if (Array.isArray(region.places)) {
          region.places = region.places.filter(function (value) { return visiblePlaces[value]; });
        }
        var hasPolygon = Array.isArray(region.polygon) && region.polygon.length >= 3;
        return hasPolygon || (region.places && region.places.length);
      });
    }
    var sliceChapter = function (item) {
      return asInt(item.ch, 0) || asInt(item.first_ch, 0) || asInt(item.start_ch, 0) || 0;
    };
    if (Array.isArray(out.time_slices)) {
      out.time_slices = out.time_slices.filter(function (item) {
        var chapter = sliceChapter(item);
        return chapter > 0 && chapter <= cutoff;
      });
    }
    return out;
  }

  function readerMeta(data, cutoff) {
    var meta = data.meta || {};
    var total = asInt(meta.chapters, 0) || 0;
    var analyzed = asInt((meta.coverage || {}).chapters_done, 0) || 0;
    var chapterMax = 1;
    (data.chapters || []).forEach(function (chapter) {
      chapterMax = Math.max(chapterMax, asInt(chapter.ch, 0) || 0);
    });
    chapterMax = Math.max(chapterMax, analyzed, 1);
    var limit = Math.max(1, Math.min(cutoff || chapterMax, chapterMax));
    return {
      cutoff_ch: limit,
      analyzed_ch: analyzed || chapterMax,
      chapter_max: chapterMax,
      total_chapters: total,
      analysis_complete: !!(total && analyzed >= total),
      is_spoiler_safe: limit < chapterMax
    };
  }

  /* 投影：只保留截断章之前读者可知的内容。 */
  function cutForReader(data, cutoff, redact) {
    var meta = readerMeta(data, cutoff);
    var limit = meta.cutoff_ch;
    var out = JSON.parse(JSON.stringify(data));
    var entityIds = {};

    var entities = [];
    (out.entities || []).forEach(function (entity) {
      var first = chapterOf(entity, 'first_ch');
      if (!(first > 0 && first <= limit)) return;
      entity = applyTextPolicy(entity, limit, redact);
      entity.power_history = (entity.power_history || []).filter(function (point) {
        return (asInt(point.ch, 0) || 0) <= limit;
      });
      var last = asInt(entity.last_ch, null);
      if (last !== null && last > limit) entity.last_ch = null;
      entities.push(entity);
      entityIds[entity.id] = true;
    });
    out.entities = closeAncestors(data.entities || [], entities, limit, redact, function (stub) {
      stub.power_history = (stub.power_history || []).filter(function (point) {
        return (asInt(point.ch, 0) || 0) <= limit;
      });
      stub.last_ch = null;
    });

    out.relations = [];
    (data.relations || []).forEach(function (relation) {
      if ((asInt(relation.first_ch, 0) || 0) > limit) return;
      var cut = cutRelation(relation, limit);
      if (!cut) return;
      if (!entityIds[cut.s] || !entityIds[cut.t]) return;
      out.relations.push(cut);
    });

    out.chapters = (out.chapters || []).filter(function (chapter) {
      return (asInt(chapter.ch, 0) || 0) <= limit;
    });
    out.chapters.forEach(function (chapter) {
      chapter.battles = (chapter.battles || []).filter(function (battle) {
        return entityIds[battle.a] && entityIds[battle.b];
      });
    });

    var limit2 = silenceThreshold(limit);
    out.foreshadows = [];
    (data.foreshadows || []).forEach(function (item) {
      if ((asInt(item.plant_ch, 0) || 0) > limit) return;
      item = JSON.parse(JSON.stringify(item));
      var payoff = asInt(item.payoff_ch, null);
      if (payoff !== null && payoff > limit) { item.payoff_ch = null; item.payoff_evidence = null; }
      var lastMention = asInt(item.last_mention_ch, null);
      if (lastMention !== null && lastMention > limit) {
        item.last_mention_ch = null;
        if ('last_mention_quote' in item) item.last_mention_quote = null;
      }
      if (redact && (redact === 'strict' ||
          (item.payoff_ch === null && limit < meta.chapter_max))) {
        delete item.note;
      }
      item.status = foreshadowStatus(item, limit, limit2);
      out.foreshadows.push(item);
    });

    out.knowledge = (out.knowledge || []).filter(function (item) {
      var truth = asInt(item.truth_ch, 0) || 0;
      var known = asInt(item.reader_known_ch, truth) || truth;
      return truth > 0 && truth <= limit && known <= limit;
    }).map(function (item) {
      var copy = JSON.parse(JSON.stringify(item));
      copy.known_by = (copy.known_by || []).filter(function (entry) {
        return (asInt(entry.ch, 0) || 0) <= limit && entityIds[entry.entity];
      });
      return copy;
    });

    var sourcePlaces = data.places || [];
    var visiblePlaces = sourcePlaces.filter(function (place) {
      if (place.virtual) return true;
      var first = chapterOf(place, 'first_ch');
      return first > 0 && first <= limit;
    });
    var placeIds = {};
    out.places = closeAncestors(sourcePlaces, visiblePlaces, limit, redact)
      .map(function (place) {
        var projected = applyTextPolicy(place, limit, redact);
        placeIds[projected.id] = true;
        return projected;
      })
      .sort(function (a, b) {
        var byLevel = (a.level || 0) - (b.level || 0);
        return byLevel || String(a.id || '').localeCompare(String(b.id || ''));
      });

    out.spatial_relations = (out.spatial_relations || []).filter(function (relation) {
      if ((asInt(relation.first_ch, 0) || 0) > limit) return false;
      if (!placeIds[relation.s] || !placeIds[relation.t]) return false;
      var evidence = relation.evidence;
      var chapter = (evidence && typeof evidence === 'object') ? asInt(evidence.ch, null) : null;
      return (chapter === null ? limit : chapter) <= limit;
    });

    out.concepts = (out.concepts || []).filter(function (item) {
      var first = chapterOf(item, 'first_ch');
      return first > 0 && first <= limit;
    }).map(function (item) { return applyTextPolicy(item, limit, redact); });

    var usedRealms = {};
    entities.forEach(function (entity) {
      (entity.power_history || []).forEach(function (point) {
        if (point.realm) usedRealms[point.realm] = true;
      });
    });
    out.realms = (out.realms || []).filter(function (realm) {
      var first = chapterOf(realm, 'first_ch');
      return first <= limit || usedRealms[realm.id];
    }).map(function (realm) {
      var first = chapterOf(realm, 'first_ch');
      if (first > limit) realm = Object.assign({}, realm, { _structure_only: true });
      return applyTextPolicy(realm, limit, redact);
    });

    out.volumes = (out.volumes || []).filter(function (volume) {
      return (asInt(volume.first_ch, 0) || 1) <= limit;
    });

    if (out.map_layout && typeof out.map_layout === 'object') {
      out.map_layout = cutMapLayout(out.map_layout, placeIds, limit, entityIds);
    }

    if ('anomalies' in out) {
      out.anomalies = (out.anomalies || []).filter(function (item) {
        var span = item.chapter_range || [];
        if (span.length) {
          var end = asInt(span[span.length - 1], 0) || 0;
          if (end && end > limit) return false;
        }
        return !(item.evidence || []).some(function (evidence) {
          if (!evidence || typeof evidence !== 'object') return false;
          var chapter = asInt(evidence.ch, null);
          if (chapter === null) chapter = coordChapter(evidence);
          return chapter !== null && chapter > limit;
        });
      });
    }

    if (out.meta && typeof out.meta === 'object') {
      var sourceMax = meta.chapter_max;
      var coverage = out.meta.coverage || (out.meta.coverage = {});
      coverage.chapters_done = limit;
      if (meta.total_chapters) {
        coverage.chapters_skipped = Math.max(0, meta.total_chapters - limit);
      }
      meta.analyzed_ch = limit;
      var projectedMax = 0;
      (out.chapters || []).forEach(function (chapter) {
        projectedMax = Math.max(projectedMax, asInt(chapter.ch, 0) || 0);
      });
      meta.chapter_max = Math.max(limit, projectedMax);
      meta.analysis_complete = !!(meta.total_chapters && limit >= meta.total_chapters);
      meta.is_spoiler_safe = limit < sourceMax;
    }

    out._reader = meta;
    return out;
  }

  /* ------------------------------------------------------------------ 索引 */

  function rebuildIndexes() {
    INDEX = {};
    INDEX.entityById = {};
    (D.entities || []).forEach(function (item) { INDEX.entityById[item.id] = item; });
    INDEX.placeById = {};
    (D.places || []).forEach(function (item) { INDEX.placeById[item.id] = item; });
    INDEX.realmById = {};
    (D.realms || []).forEach(function (item) { INDEX.realmById[item.id] = item; });
    INDEX.familyById = {};
    (D.families || []).forEach(function (item) { INDEX.familyById[item.id] = item; });
    INDEX.chapterByCh = {};
    (D.chapters || []).forEach(function (item) { INDEX.chapterByCh[item.ch] = item; });
    INDEX.orgByName = {};
    (D.entities || []).forEach(function (item) {
      if (item.type === 'org') INDEX.orgByName[item.name] = item;
    });
    INDEX.placeChildren = {};
    (D.places || []).forEach(function (place) {
      if (!place.parent) return;
      (INDEX.placeChildren[place.parent] = INDEX.placeChildren[place.parent] || []).push(place);
    });
    INDEX.placeRoots = (D.places || []).filter(function (place) { return !place.parent; });
    INDEX.relationsOf = {};
    (D.relations || []).forEach(function (relation) {
      (INDEX.relationsOf[relation.s] = INDEX.relationsOf[relation.s] || []).push(relation);
      (INDEX.relationsOf[relation.t] = INDEX.relationsOf[relation.t] || []).push(relation);
    });
    INDEX.degree = {};
    (D.relations || []).forEach(function (relation) {
      INDEX.degree[relation.s] = (INDEX.degree[relation.s] || 0) + 1;
      INDEX.degree[relation.t] = (INDEX.degree[relation.t] || 0) + 1;
    });
  }

  function entityName(id) {
    var item = INDEX.entityById && INDEX.entityById[id];
    return item ? item.name : id;
  }

  function placeName(id) {
    var item = INDEX.placeById && INDEX.placeById[id];
    return item ? item.name : id;
  }

  function placePath(place) {
    var chain = [], current = place, guard = 0;
    while (current && guard++ < 32) {
      chain.unshift(current);
      current = current.parent ? INDEX.placeById[current.parent] : null;
    }
    return chain;
  }

  /* ------------------------------------------------------------------ 头部 */

  function renderHead() {
    var meta = D.meta || {};
    $('title').textContent = meta.title || '小说设定地图集';
    var parts = [];
    if (meta.genre) parts.push(meta.genre);
    if (meta.platform) parts.push(meta.platform);
    if (meta.status) parts.push(meta.status);
    $('tag').textContent = parts.length ? parts.join(' · ') : '已加载';
    document.title = (meta.title || '小说设定地图集') + ' · 小说设定地图集';

    var stats = $('stats');
    clear(stats);
    var overdue = (D.foreshadows || []).filter(function (f) { return f.status === 'overdue'; }).length;
    var rows = [
      ['实体', (D.entities || []).length, false],
      ['章节', (D.chapters || []).length, false],
      ['地点', (D.places || []).length, false],
      ['伏笔', (D.foreshadows || []).length, overdue > 0],
      ['境界', (D.realms || []).length, false]
    ];
    rows.forEach(function (row) {
      var span = el('span', row[2] ? 'warn' : '');
      span.appendChild(document.createTextNode(row[0] + ' '));
      span.appendChild(el('b', '', row[1]));
      if (row[2]) span.appendChild(document.createTextNode('（' + overdue + ' 超期）'));
      stats.appendChild(span);
    });

    var dot = $('fsDot');
    dot.hidden = overdue === 0;
  }

  function renderReader() {
    var bar = $('readerBar');
    bar.hidden = false;
    var input = $('cutoff');
    input.max = String(CHAPTER_MAX);
    input.value = String(CUTOFF);
    $('cutoffLabel').textContent = '第 ' + CUTOFF + ' 章';
    $('readerHint').textContent = CUTOFF < CHAPTER_MAX
      ? '只显示第 ' + CUTOFF + ' 章之前的人物、地点、关系和地图层'
      : '已显示全部已分析章节';
  }

  /* ------------------------------------------------------------------ 面板 */

  function openPanel(build) {
    var body = $('panelBody');
    clear(body);
    build(body);
    $('panel').hidden = false;
  }

  function closePanel() { $('panel').hidden = true; }

  function appendKv(parent, pairs) {
    var box = el('div', 'kv');
    pairs.forEach(function (pair) {
      if (pair[1] === null || pair[1] === undefined || pair[1] === '') return;
      box.appendChild(el('span', 'k', pair[0]));
      box.appendChild(el('span', 'v', pair[1]));
    });
    if (box.childNodes.length) parent.appendChild(box);
  }

  function appendEvidence(parent, evidence) {
    (Array.isArray(evidence) ? evidence : [evidence]).forEach(function (item) {
      if (!item) return;
      var box = el('div', 'ev');
      var quote = typeof item === 'string' ? '' : (item.quote || '');
      var coord = typeof item === 'string' ? item : (item.coordinate || '');
      if (quote) box.appendChild(el('div', 'q', '「' + quote + '」'));
      if (coord) box.appendChild(el('div', 'c', coord));
      parent.appendChild(box);
    });
  }

  function entityIcon(type) {
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'ic entity-icon');
    var use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', '#i-' + (TYPE_NAME[type] ? type : 'item'));
    svg.appendChild(use);
    return svg;
  }

  function showEntity(id) {
    var entity = INDEX.entityById[id];
    if (!entity) return;
    openPanel(function (body) {
      var head = el('h3');
      head.appendChild(entityIcon(entity.type));
      head.appendChild(document.createTextNode(' ' + (entity.name || id)));
      body.appendChild(head);
      var sub = [TYPE_NAME[entity.type] || entity.type];
      if (entity.group) sub.push(entity.group);
      if (entity.first_ch) sub.push('首现第 ' + entity.first_ch + ' 章');
      body.appendChild(el('div', 'sub', sub.join(' · ')));

      var safety = entity._text_safety || {};
      if (entity.desc) {
        body.appendChild(el('div', '', entity.desc));
        if (safety.desc === 'unbounded') {
          body.appendChild(el('div', 'badge warn', '全书视角文本，可能含后文信息'));
        }
      }
      var attrs = entity.attrs || {};
      var attrPairs = Object.keys(attrs).map(function (key) { return [key, attrs[key]]; });
      if (attrPairs.length) {
        body.appendChild(el('div', 'sec-title', '属性'));
        appendKv(body, attrPairs);
      }

      var history = entity.power_history || [];
      if (history.length) {
        body.appendChild(el('div', 'sec-title', '战力时间线'));
        var table = el('table');
        var thead = el('thead');
        var hr = el('tr');
        ['章', '境界', '备注'].forEach(function (label) { hr.appendChild(el('th', '', label)); });
        thead.appendChild(hr); table.appendChild(thead);
        var tbody = el('tbody');
        sortedBy(history, function (p) { return asInt(p.ch, 0) || 0; }).forEach(function (point) {
          var tr = el('tr');
          tr.appendChild(el('td', '', point.ch || ''));
          var realm = INDEX.realmById[point.realm];
          tr.appendChild(el('td', '', realm ? realm.name : (point.realm || '')));
          tr.appendChild(el('td', '', point.note || ''));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
      }

      var relations = (INDEX.relationsOf[id] || []);
      if (relations.length) {
        body.appendChild(el('div', 'sec-title', '关系'));
        relations.forEach(function (relation) {
          var other = relation.s === id ? relation.t : relation.s;
          var row = el('div', 'row');
          row.appendChild(el('span', 'n', entityName(other)));
          row.appendChild(el('span', 'badge', REL_CN[relation.type] || relation.type));
          if (relation.label) row.appendChild(el('span', 'd', relation.label));
          row.style.cursor = 'pointer';
          row.addEventListener('click', function () { showEntity(other); });
          body.appendChild(row);
        });
      }

      var aliases = entity.aliases || [];
      if (aliases.length) {
        body.appendChild(el('div', 'sec-title', '别名'));
        body.appendChild(el('div', 'chips', aliases.join('、')));
      }
    });
  }

  function showPlace(id) {
    var place = INDEX.placeById[id];
    if (!place) return;
    openPanel(function (body) {
      body.appendChild(el('h3', '', place.name || id));
      var sub = ['L' + (place.level || '?')];
      if (place.branch) sub.push(place.branch);
      if (place.first_ch) sub.push('首现第 ' + place.first_ch + ' 章');
      body.appendChild(el('div', 'sub', sub.join(' · ')));

      var path = placePath(place).map(function (item) { return item.name; });
      body.appendChild(el('div', 'muted', path.join(' › ')));

      if (place.desc) body.appendChild(el('div', '', place.desc));
      var attrs = place.attrs || {};
      var pairs = Object.keys(attrs).map(function (key) { return [key, attrs[key]]; });
      if (pairs.length) {
        body.appendChild(el('div', 'sec-title', '属性'));
        appendKv(body, pairs);
      }
      var children = INDEX.placeChildren[id] || [];
      if (children.length) {
        body.appendChild(el('div', 'sec-title', '下辖'));
        var chips = el('div', 'chips');
        children.forEach(function (child) {
          var chip = el('span', 'chip', child.name);
          chip.addEventListener('click', function () { showPlace(child.id); });
          chips.appendChild(chip);
        });
        body.appendChild(chips);
      }
      var relations = (D.spatial_relations || []).filter(function (relation) {
        return relation.s === id || relation.t === id;
      });
      if (relations.length) {
        body.appendChild(el('div', 'sec-title', '空间关系'));
        relations.forEach(function (relation) {
          var other = relation.s === id ? relation.t : relation.s;
          var row = el('div', 'row');
          row.appendChild(el('span', 'n', placeName(other)));
          row.appendChild(el('span', 'badge', relation.kind || ''));
          row.appendChild(el('span', 'd', relation.value || ''));
          body.appendChild(row);
          appendEvidence(body, relation.evidence);
        });
      }
    });
  }

  function showChapter(ch) {
    var chapter = INDEX.chapterByCh[ch];
    if (!chapter) return;
    openPanel(function (body) {
      body.appendChild(el('h3', '', '第 ' + ch + ' 章 · ' + (chapter.title || '')));
      var sub = [];
      if (chapter.volume) sub.push(chapter.volume);
      if (chapter.words) sub.push(chapter.words + ' 字');
      if (chapter.emotion) sub.push(chapter.emotion);
      body.appendChild(el('div', 'sub', sub.join(' · ')));
      if (chapter.summary) body.appendChild(el('div', '', chapter.summary));
      if (chapter.hook) {
        body.appendChild(el('div', 'sec-title', '钩子'));
        body.appendChild(el('div', '', (chapter.hook_type ? '［' + chapter.hook_type + '］' : '') + chapter.hook));
      }
      if (typeof chapter.tension === 'number') {
        body.appendChild(el('div', 'sec-title', '张力'));
        var bar = el('div', 'bar');
        var fill = el('i');
        fill.style.width = Math.round(chapter.tension * 100) + '%';
        bar.appendChild(fill);
        body.appendChild(bar);
      }
      var battles = chapter.battles || [];
      if (battles.length) {
        body.appendChild(el('div', 'sec-title', '交锋'));
        battles.forEach(function (battle) {
          body.appendChild(el('div', 'row',
            entityName(battle.a) + ' 对 ' + entityName(battle.b)));
        });
      }
    });
  }

  /* ------------------------------------------------------------------ 总览 */

  function renderHome() {
    var root = $('homeBody') || $('home');
    clear(root);
    var stats = (D.meta || {}).stats || {};
    var cards = [
      ['人物', stats.characters !== undefined ? stats.characters
        : (D.entities || []).filter(function (e) { return e.type === 'character'; }).length,
       '登场角色'],
      ['势力', stats.organizations !== undefined ? stats.organizations
        : (D.entities || []).filter(function (e) { return e.type === 'org'; }).length,
       '组织与宗门'],
      ['地点', (D.places || []).length, '地理层级'],
      ['伏笔', (D.foreshadows || []).length,
       (D.foreshadows || []).filter(function (f) { return f.status === 'paid'; }).length + ' 条已回收'],
      ['境界', (D.realms || []).length, (D.families || []).length + ' 个体系'],
      ['章节', (D.chapters || []).length, '已分析']
    ];
    var cardBox = el('div', 'home-cards');
    cards.forEach(function (row) {
      var card = el('button', 'card home-card');
      card.type = 'button';
      card.appendChild(el('div', 'hc-k', row[0]));
      card.appendChild(el('div', 'hc-v', row[1]));
      card.appendChild(el('div', 'hc-n', row[2]));
      cardBox.appendChild(card);
    });
    root.appendChild(cardBox);

    var evidence = stats.evidence;
    if (evidence) {
      root.appendChild(el('h2', 'sec-title', '证据覆盖'));
      var box = el('div', 'card');
      appendKv(box, [
        ['章级坐标', evidence.coord + ' / ' + evidence.total + '（' + evidence.pct + '%）'],
        ['段级坐标', evidence.para + ' / ' + evidence.paraTotal]
      ]);
      root.appendChild(box);
    }

    root.appendChild(el('h2', 'sec-title', '入口'));
    var entries = $('homeEntries');
    if (entries && (!entries.parentNode || !entries.parentNode.isSameNode(root))) {
      root.appendChild(entries);
    }

    var open = (D.foreshadows || []).filter(function (f) { return f.status !== 'paid'; });
    if (open.length) {
      root.appendChild(el('h2', 'sec-title', '未回收伏笔'));
      open.slice(0, 12).forEach(function (item) {
        var row = el('div', 'row');
        row.appendChild(el('span', 'n', '第 ' + item.plant_ch + ' 章'));
        row.appendChild(el('span', 'd', item.content || ''));
        var meta = STATUS_META[item.status] || { text: item.status, cls: '' };
        row.appendChild(el('span', 'badge ' + meta.cls, meta.text));
        root.appendChild(row);
      });
    }
  }

  /* ------------------------------------------------------------------ 百科 */

  function renderWiki() {
    var root = $('wiki');
    clear(root);
    var entities = D.entities || [];
    if (!entities.length) { root.appendChild(el('div', 'muted', '暂无实体')); return; }

    root.appendChild(el('h2', 'sec-title', '人物与势力'));
    var grid = el('div', 'grid');
    sortedBy(entities, function (e) { return (e.first_ch || 0) + (e.name || ''); })
      .forEach(function (entity) {
        var card = el('div', 'card home-entry');
        var head = el('div', 'row');
        head.appendChild(entityIcon(entity.type));
        head.appendChild(el('span', 'n', entity.name || entity.id));
        head.appendChild(el('span', 'badge', TYPE_NAME[entity.type] || entity.type));
        card.appendChild(head);
        if (entity.group) card.appendChild(el('div', 'muted', entity.group));
        if (entity.desc) card.appendChild(el('div', 'd', entity.desc));
        card.addEventListener('click', function () { showEntity(entity.id); });
        grid.appendChild(card);
      });
    root.appendChild(grid);

    var concepts = D.concepts || [];
    if (concepts.length) {
      root.appendChild(el('h2', 'sec-title', '设定'));
      var cgrid = el('div', 'grid');
      concepts.forEach(function (concept) {
        var card = el('div', 'card');
        card.appendChild(el('div', 'n', concept.name || concept.id));
        card.appendChild(el('div', 'muted', concept.kind || ''));
        if (concept.desc) card.appendChild(el('div', 'd', concept.desc));
        var rules = concept.rules || [];
        if (rules.length) card.appendChild(el('div', 'chips', rules.join('；')));
        cgrid.appendChild(card);
      });
      root.appendChild(cgrid);
    }
  }

  /* ------------------------------------------------------------------ 地点志 */

  function renderGeo() {
    var root = $('geo');
    clear(root);
    var places = D.places || [];
    if (!places.length) { root.appendChild(el('div', 'muted', '暂无地点')); return; }

    var byLevel = groupBy(places, function (place) { return place.level || 0; });
    Object.keys(byLevel).sort().forEach(function (level) {
      root.appendChild(el('h2', 'sec-title', 'L' + level + ' 层'));
      var grid = el('div', 'grid');
      sortedBy(byLevel[level], function (p) { return p.name || p.id; })
        .forEach(function (place) {
          var card = el('div', 'card home-entry');
          card.appendChild(el('div', 'n', place.name || place.id));
          var sub = [place.branch || ''];
          if (place.first_ch) sub.push('首现第 ' + place.first_ch + ' 章');
          card.appendChild(el('div', 'muted', sub.filter(Boolean).join(' · ')));
          if (place.desc) card.appendChild(el('div', 'd', place.desc));
          card.addEventListener('click', function () { showPlace(place.id); });
          grid.appendChild(card);
        });
      root.appendChild(grid);
    });
  }

  /* ------------------------------------------------------------------ 节奏 */

  function renderRhythm() {
    var root = $('rhythm');
    clear(root);
    var chapters = sortedBy(D.chapters || [], function (c) { return asInt(c.ch, 0) || 0; });
    if (!chapters.length) { root.appendChild(el('div', 'muted', '暂无章节')); return; }

    root.appendChild(el('h2', 'sec-title', '张力曲线'));
    var timeline = el('div', 'timeline');
    chapters.forEach(function (chapter) {
      var row = el('div', 'tl-row');
      row.appendChild(el('span', 'ch', '第 ' + chapter.ch + ' 章'));
      var bar = el('div', 'bar');
      var fill = el('i');
      var tension = typeof chapter.tension === 'number' ? chapter.tension : 0;
      fill.style.width = Math.round(tension * 100) + '%';
      fill.style.background = EMOTION_COLOR[chapter.emotion] || PALETTE.accent;
      bar.appendChild(fill);
      row.appendChild(bar);
      row.style.cursor = 'pointer';
      row.addEventListener('click', function () { showChapter(chapter.ch); });
      timeline.appendChild(row);
    });
    root.appendChild(timeline);

    root.appendChild(el('h2', 'sec-title', '章节表'));
    var table = el('table');
    var thead = el('thead'), hr = el('tr');
    ['章', '标题', '字数', '情绪', '钩子'].forEach(function (label) {
      hr.appendChild(el('th', '', label));
    });
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = el('tbody');
    chapters.forEach(function (chapter) {
      var tr = el('tr');
      tr.appendChild(el('td', '', chapter.ch));
      tr.appendChild(el('td', '', chapter.title || ''));
      tr.appendChild(el('td', '', chapter.words || ''));
      tr.appendChild(el('td', '', chapter.emotion || ''));
      tr.appendChild(el('td', '', chapter.hook || ''));
      tr.style.cursor = 'pointer';
      tr.addEventListener('click', function () { showChapter(chapter.ch); });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    root.appendChild(table);
  }

  /* ------------------------------------------------------------------ 境界 */

  function renderRealms() {
    var root = $('realms');
    clear(root);
    var families = D.families || [];
    var realms = D.realms || [];
    if (!realms.length) { root.appendChild(el('div', 'muted', '暂无境界体系')); return; }

    var byFamily = groupBy(realms, function (realm) { return realm.family || ''; });
    families.concat([{ id: '', name: '未归类' }]).forEach(function (family) {
      var list = byFamily[family.id] || [];
      if (!list.length) return;
      root.appendChild(el('h2', 'sec-title', (family.name || family.id) + '（' + list.length + ' 级）'));
      var table = el('table');
      var thead = el('thead'), hr = el('tr');
      ['序', '境界', '小境界', '首现章', '来源'].forEach(function (label) {
        hr.appendChild(el('th', '', label));
      });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = el('tbody');
      sortedBy(list, function (r) { return asInt(r.rank, 0) || 0; }).forEach(function (realm) {
        var tr = el('tr');
        tr.appendChild(el('td', '', realm.rank || ''));
        tr.appendChild(el('td', 'n', realm.name || realm.id));
        tr.appendChild(el('td', '', (realm.stages || []).join(' / ')));
        tr.appendChild(el('td', '', realm.first_ch || ''));
        tr.appendChild(el('td', '', realm.origin || ''));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      root.appendChild(table);
    });

    var withHistory = (D.entities || []).filter(function (entity) {
      return (entity.power_history || []).length;
    });
    if (withHistory.length) {
      root.appendChild(el('h2', 'sec-title', '战力时间线'));
      withHistory.forEach(function (entity) {
        var row = el('div', 'row');
        row.appendChild(el('span', 'n', entity.name));
        var text = sortedBy(entity.power_history, function (p) { return asInt(p.ch, 0) || 0; })
          .map(function (point) {
            var realm = INDEX.realmById[point.realm];
            return '第' + point.ch + '章 ' + (realm ? realm.name : point.realm);
          }).join(' → ');
        row.appendChild(el('span', 'd', text));
        row.style.cursor = 'pointer';
        row.addEventListener('click', function () { showEntity(entity.id); });
        root.appendChild(row);
      });
    }
  }

  /* ------------------------------------------------------------------ 伏笔 */

  function renderForeshadow() {
    var root = $('foreshadow');
    clear(root);
    var items = D.foreshadows || [];
    if (!items.length) { root.appendChild(el('div', 'muted', '暂无伏笔')); return; }

    var counts = {};
    items.forEach(function (item) {
      counts[item.status] = (counts[item.status] || 0) + 1;
    });
    var head = el('div', 'chips');
    Object.keys(counts).forEach(function (status) {
      var meta = STATUS_META[status] || { text: status, cls: '' };
      head.appendChild(el('span', 'badge ' + meta.cls, meta.text + ' ' + counts[status]));
    });
    root.appendChild(head);

    var span = Math.max(1, ANALYZED);
    var limit = silenceThreshold(span);
    root.appendChild(el('div', 'muted',
      '沉默超过 ' + limit + ' 章（按已分析 ' + span + ' 章的 15% 取整，下限 50）视为超期'));

    root.appendChild(el('h2', 'sec-title', '清单'));
    var table = el('table');
    var thead = el('thead'), hr = el('tr');
    ['状态', '内容', '埋设', '回收', '线索', '重要度'].forEach(function (label) {
      hr.appendChild(el('th', '', label));
    });
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = el('tbody');
    sortedBy(items, function (f) { return (asInt(f.plant_ch, 0) || 0); }).forEach(function (item) {
      var tr = el('tr');
      var meta = STATUS_META[item.status] || { text: item.status, cls: '' };
      var statusCell = el('td');
      statusCell.appendChild(el('span', 'badge ' + meta.cls, meta.text));
      tr.appendChild(statusCell);
      tr.appendChild(el('td', '', item.content || ''));
      tr.appendChild(el('td', '', item.plant_ch || ''));
      tr.appendChild(el('td', '', item.payoff_ch || '—'));
      tr.appendChild(el('td', '', item.thread || ''));
      tr.appendChild(el('td', '', typeof item.importance === 'number'
        ? item.importance.toFixed(2) : ''));
      tbody.appendChild(tr);
      if (item.plant_evidence) {
        var evRow = el('tr');
        var evCell = el('td');
        evCell.colSpan = 6;
        appendEvidence(evCell, item.plant_evidence);
        if (item.payoff_evidence) appendEvidence(evCell, item.payoff_evidence);
        evRow.appendChild(evCell);
        tbody.appendChild(evRow);
      }
    });
    table.appendChild(tbody);
    root.appendChild(table);
  }

  /* ------------------------------------------------------------------ 疑点 */

  function renderAnomalies() {
    var root = $('anomalies');
    clear(root);
    var items = D.anomalies || [];
    if (!items.length) {
      root.appendChild(el('div', 'muted',
        '没有疑点数据（构建时加 --with-anomalies 才会注入）'));
      return;
    }
    root.appendChild(el('h2', 'sec-title', '疑点 ' + items.length + ' 条'));
    items.forEach(function (item) {
      var card = el('div', 'card');
      var head = el('div', 'row');
      head.appendChild(el('span', 'n', item.title || item.kind || item.id));
      head.appendChild(el('span', 'badge ' +
        (item.severity === 'high' ? 'bad' : (item.severity === 'warning' ? 'warn' : '')),
        item.severity || ''));
      card.appendChild(head);
      if (item.detail) card.appendChild(el('div', 'd', item.detail));
      var span = item.chapter_range || [];
      if (span.length) card.appendChild(el('div', 'muted', '第 ' + span.join('–') + ' 章'));
      appendEvidence(card, item.evidence);
      root.appendChild(card);
    });
  }

  /* ------------------------------------------------------------------ 版图 */

  function renderPower() {
    var holder = $('powerBody') || $('power');
    clear(holder);
    var entities = D.entities || [];
    var orgs = entities.filter(function (entity) { return entity.type === 'org'; });
    if (!orgs.length) { holder.appendChild(el('div', 'muted', '暂无势力')); return; }

    var owned = (document.querySelector('[data-power-scope="owned"]') || {}).classList;
    var onlyOwned = !!owned && owned.contains('on');

    var members = {};
    entities.forEach(function (entity) {
      if (!entity.group) return;
      (members[entity.group] = members[entity.group] || []).push(entity);
    });

    holder.appendChild(el('h2', 'sec-title', '势力'));
    var grid = el('div', 'grid');
    sortedBy(orgs, function (o) { return o.name || o.id; }).forEach(function (org) {
      var list = members[org.name] || [];
      if (onlyOwned && !list.length) return;
      var card = el('div', 'card');
      card.appendChild(el('div', 'n', org.name || org.id));
      card.appendChild(el('div', 'muted', '成员 ' + list.length));
      if (org.desc) card.appendChild(el('div', 'd', org.desc));
      var chips = el('div', 'chips');
      list.slice(0, 12).forEach(function (member) {
        var chip = el('span', 'chip', member.name);
        chip.addEventListener('click', function () { showEntity(member.id); });
        chips.appendChild(chip);
      });
      card.appendChild(chips);
      card.addEventListener('click', function (event) {
        if (event.target.classList.contains('chip')) return;
        showEntity(org.id);
      });
      grid.appendChild(card);
    });
    holder.appendChild(grid);
  }

  /* ------------------------------------------------------------------ 图谱 */

  var GRAPH = { nodes: [], links: [], scale: 1, offsetX: 0, offsetY: 0, drag: null };

  function buildGraph(scope, group) {
    var entities = (D.entities || []).filter(function (entity) {
      if (group && entity.group !== group) return false;
      return true;
    });
    var ids = {};
    entities.forEach(function (entity) { ids[entity.id] = true; });
    var relations = (D.relations || []).filter(function (relation) {
      return ids[relation.s] && ids[relation.t];
    });
    if (scope === 'core') {
      var core = {};
      relations.forEach(function (relation) {
        core[relation.s] = (core[relation.s] || 0) + 1;
        core[relation.t] = (core[relation.t] || 0) + 1;
      });
      var threshold = Math.max(2, Math.ceil(relations.length / 12));
      entities = entities.filter(function (entity) {
        return (core[entity.id] || 0) >= threshold || entity.type === 'org';
      });
      ids = {};
      entities.forEach(function (entity) { ids[entity.id] = true; });
      relations = relations.filter(function (relation) {
        return ids[relation.s] && ids[relation.t];
      });
    }
    return { nodes: entities, links: relations };
  }

  function layoutGraph(nodes, links, width, height) {
    var rand = seeded(nodes.length * 7919 + links.length * 104729 + 1);
    var index = {};
    nodes.forEach(function (node, i) {
      node._x = width / 2 + (rand() - 0.5) * width * 0.7;
      node._y = height / 2 + (rand() - 0.5) * height * 0.7;
      node._vx = 0; node._vy = 0;
      node._r = 8 + Math.min(14, (INDEX.degree[node.id] || 0) * 2);
      index[node.id] = i;
    });
    var iterations = 180;
    for (var step = 0; step < iterations; step++) {
      var cooling = 1 - step / iterations;
      for (var i = 0; i < nodes.length; i++) {
        for (var j = i + 1; j < nodes.length; j++) {
          var a = nodes[i], b = nodes[j];
          var dx = a._x - b._x, dy = a._y - b._y;
          var dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
          var force = 2400 / (dist * dist);
          a._vx += (dx / dist) * force; a._vy += (dy / dist) * force;
          b._vx -= (dx / dist) * force; b._vy -= (dy / dist) * force;
        }
      }
      links.forEach(function (link) {
        var a = nodes[index[link.s]], b = nodes[index[link.t]];
        if (!a || !b) return;
        var dx = b._x - a._x, dy = b._y - a._y;
        var dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
        var force = (dist - 120) * 0.02;
        a._vx += (dx / dist) * force; a._vy += (dy / dist) * force;
        b._vx -= (dx / dist) * force; b._vy -= (dy / dist) * force;
      });
      nodes.forEach(function (node) {
        node._vx += (width / 2 - node._x) * 0.004;
        node._vy += (height / 2 - node._y) * 0.004;
        node._x += node._vx * cooling * 0.6;
        node._y += node._vy * cooling * 0.6;
        node._vx *= 0.6; node._vy *= 0.6;
      });
    }
  }

  function drawGraph() {
    var canvas = $('canvas');
    var ratio = window.devicePixelRatio || 1;
    var width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    var ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.translate(GRAPH.offsetX, GRAPH.offsetY);
    ctx.scale(GRAPH.scale, GRAPH.scale);

    GRAPH.links.forEach(function (link) {
      var a = GRAPH.byId[link.s], b = GRAPH.byId[link.t];
      if (!a || !b) return;
      ctx.beginPath();
      ctx.moveTo(a._x, a._y);
      ctx.lineTo(b._x, b._y);
      ctx.strokeStyle = REL_STYLE[link.type] || REL_STYLE.other;
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = 1 + (link.weight || 0.5) * 2;
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    GRAPH.nodes.forEach(function (node) {
      ctx.beginPath();
      ctx.arc(node._x, node._y, node._r, 0, Math.PI * 2);
      ctx.fillStyle = node.type === 'org' ? PALETTE.accent : PALETTE.ink;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = PALETTE.paper;
      ctx.stroke();
      ctx.fillStyle = PALETTE.ink;
      ctx.font = '12px ' + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'center';
      ctx.fillText(node.name || node.id, node._x, node._y + node._r + 13);
    });
    ctx.restore();
  }

  function renderGraph() {
    var scope = $('scopeCore').classList.contains('on') ? 'core' : 'all';
    var group = $('groupFilter').value || '';
    var built = buildGraph(scope, group);
    GRAPH.nodes = built.nodes;
    GRAPH.links = built.links;
    GRAPH.byId = {};
    GRAPH.nodes.forEach(function (node) { GRAPH.byId[node.id] = node; });
    GRAPH.scale = 1; GRAPH.offsetX = 0; GRAPH.offsetY = 0;
    var canvas = $('canvas');
    layoutGraph(GRAPH.nodes, GRAPH.links, canvas.clientWidth || 800, canvas.clientHeight || 600);
    drawGraph();
    renderLegend();
  }

  function renderLegend() {
    var box = $('legend');
    clear(box);
    box.appendChild(el('div', 'sec-title', '图例'));
    Object.keys(TYPE_NAME).forEach(function (type) {
      var line = el('div', 'lg-line');
      var swatch = el('span', 'lg-swatch');
      swatch.style.background = type === 'org' ? PALETTE.accent : PALETTE.ink;
      line.appendChild(swatch);
      line.appendChild(el('span', 'n', TYPE_NAME[type]));
      box.appendChild(line);
    });
    box.appendChild(el('div', 'sec-title', '关系'));
    Object.keys(REL_CN).forEach(function (type) {
      var line = el('div', 'lg-line');
      var swatch = el('span', 'lg-swatch');
      swatch.style.background = REL_STYLE[type];
      line.appendChild(swatch);
      line.appendChild(el('span', 'n', REL_CN[type]));
      box.appendChild(line);
    });
  }

  function bindGraph() {
    var canvas = $('canvas');
    var hit = function (x, y) {
      var localX = (x - GRAPH.offsetX) / GRAPH.scale;
      var localY = (y - GRAPH.offsetY) / GRAPH.scale;
      for (var i = GRAPH.nodes.length - 1; i >= 0; i--) {
        var node = GRAPH.nodes[i];
        var dx = localX - node._x, dy = localY - node._y;
        if (dx * dx + dy * dy <= node._r * node._r) return node;
      }
      return null;
    };
    canvas.addEventListener('mousedown', function (event) {
      var rect = canvas.getBoundingClientRect();
      var node = hit(event.clientX - rect.left, event.clientY - rect.top);
      GRAPH.drag = { node: node, x: event.clientX, y: event.clientY,
                     moved: false };
      canvas.classList.add('dragging');
    });
    window.addEventListener('mousemove', function (event) {
      if (!GRAPH.drag) return;
      var dx = event.clientX - GRAPH.drag.x, dy = event.clientY - GRAPH.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) GRAPH.drag.moved = true;
      GRAPH.drag.x = event.clientX; GRAPH.drag.y = event.clientY;
      if (GRAPH.drag.node) {
        GRAPH.drag.node._x += dx / GRAPH.scale;
        GRAPH.drag.node._y += dy / GRAPH.scale;
      } else {
        GRAPH.offsetX += dx; GRAPH.offsetY += dy;
      }
      drawGraph();
    });
    window.addEventListener('mouseup', function () {
      if (GRAPH.drag && GRAPH.drag.node && !GRAPH.drag.moved) {
        showEntity(GRAPH.drag.node.id);
      }
      GRAPH.drag = null;
      canvas.classList.remove('dragging');
    });
    canvas.addEventListener('wheel', function (event) {
      event.preventDefault();
      var factor = event.deltaY < 0 ? 1.1 : 0.9;
      GRAPH.scale = Math.max(0.3, Math.min(4, GRAPH.scale * factor));
      drawGraph();
    }, { passive: false });
    $('scopeCore').addEventListener('click', function () {
      $('scopeCore').classList.add('on'); $('scopeAll').classList.remove('on');
      renderGraph();
    });
    $('scopeAll').addEventListener('click', function () {
      $('scopeAll').classList.add('on'); $('scopeCore').classList.remove('on');
      renderGraph();
    });
    $('groupFilter').addEventListener('change', renderGraph);
    $('legendToggle').addEventListener('click', function () {
      var box = $('legend');
      box.hidden = !box.hidden;
      $('legendToggle').setAttribute('aria-expanded', String(!box.hidden));
    });
  }

  function fillGroupFilter() {
    var select = $('groupFilter');
    var current = select.value;
    clear(select);
    select.appendChild(new Option('全部势力', ''));
    var groups = {};
    (D.entities || []).forEach(function (entity) {
      if (entity.group) groups[entity.group] = true;
    });
    Object.keys(groups).sort().forEach(function (name) {
      select.appendChild(new Option(name, name));
    });
    select.value = current;
  }

  /* ------------------------------------------------------------------ 地图 */

  var MAP = {
    scale: 1, offsetX: 0, offsetY: 0, layer: '', slice: '', mode: 'map2d',
    political: true, drag: null, images: {}, assets: {}, drawn: []
  };

  function loadAssetImages() {
    var assets = (D._assets || {});
    var list = (assets.assets || []).concat(assets.support_assets || []);
    list.forEach(function (asset) {
      if (!asset.web || !asset.src) return;
      MAP.assets[asset.id] = asset;
      var image = new Image();
      image.onload = function () { MAP.images[asset.id] = image; drawMap(); };
      image.src = asset.src;
    });
  }

  function mapLayout() { return D.map_layout || null; }

  function mapCanvasSize() {
    var canvas = $('mapCanvas');
    var ratio = window.devicePixelRatio || 1;
    var width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return null;
    if (canvas.width !== Math.round(width * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    return { width: width, height: height, ratio: ratio };
  }

  function toCanvas(point, size) {
    return {
      x: (point[0] / 100) * size.width * MAP.scale + MAP.offsetX,
      y: (point[1] / 100) * size.height * MAP.scale + MAP.offsetY
    };
  }

  function catmullRom(points) {
    if (points.length < 3) return points;
    var out = [];
    for (var i = 0; i < points.length - 1; i++) {
      var p0 = points[Math.max(0, i - 1)], p1 = points[i];
      var p2 = points[i + 1], p3 = points[Math.min(points.length - 1, i + 2)];
      for (var t = 0; t <= 1; t += 0.1) {
        var t2 = t * t, t3 = t2 * t;
        out.push([
          0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                 (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                 (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
          0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                 (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                 (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
        ]);
      }
    }
    out.push(points[points.length - 1]);
    return out;
  }

  function polygonCentroid(points) {
    var area = 0, cx = 0, cy = 0;
    for (var i = 0; i < points.length; i++) {
      var p = points[i], q = points[(i + 1) % points.length];
      var cross = p[0] * q[1] - q[0] * p[1];
      area += cross; cx += (p[0] + q[0]) * cross; cy += (p[1] + q[1]) * cross;
    }
    if (!area) {
      var sx = 0, sy = 0;
      points.forEach(function (p) { sx += p[0]; sy += p[1]; });
      return [sx / points.length, sy / points.length];
    }
    return [cx / (3 * area), cy / (3 * area)];
  }

  function drawMarker(ctx, kind, x, y, size, color) {
    ctx.fillStyle = color;
    ctx.strokeStyle = PALETTE.paper;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    if (kind === 'city') {
      ctx.rect(x - size, y - size, size * 2, size * 2);
    } else if (kind === 'sect') {
      ctx.moveTo(x, y - size * 1.2);
      ctx.lineTo(x + size * 1.1, y + size);
      ctx.lineTo(x - size * 1.1, y + size);
      ctx.closePath();
    } else if (kind === 'secret') {
      ctx.moveTo(x, y - size * 1.2);
      ctx.lineTo(x + size, y);
      ctx.lineTo(x, y + size * 1.2);
      ctx.lineTo(x - size, y);
      ctx.closePath();
    } else {
      ctx.arc(x, y, size, 0, Math.PI * 2);
    }
    ctx.fill();
    ctx.stroke();
  }

  function visibleNodes(layout) {
    var nodes = layout.nodes || [];
    var slice = null;
    if (MAP.slice) {
      slice = (layout.time_slices || []).filter(function (item) {
        return String(item.ch) === String(MAP.slice);
      })[0] || null;
    }
    return nodes.filter(function (node) {
      if (MAP.layer && node.layer && node.layer !== MAP.layer) return false;
      if (slice && Array.isArray(slice.nodes) && slice.nodes.indexOf(node.place) < 0) {
        return false;
      }
      return true;
    });
  }

  /* ---- 印记编排：由策略决定的自动配图决策层 ---- */

  var STAMP_POLICIES = ['all', 'landmarks', 'containers', 'none'];
  var REGION_SIZINGS = ['stamp-count', 'extent', 'content', 'authored'];
  var STAMP_DEFAULTS = { terrain: 14, water: 10, architecture: 8, vegetation: 6, stamp: 7 };

  function stampPolicyOf(atlas) {
    return STAMP_POLICIES.indexOf(atlas.stampPolicy) >= 0 ? atlas.stampPolicy : 'landmarks';
  }
  function regionSizingOf(atlas) {
    if (REGION_SIZINGS.indexOf(atlas.regionSizing) >= 0) return atlas.regionSizing;
    return stampPolicyOf(atlas) === 'all' ? 'content' : 'stamp-count';
  }
  function maxPerRegionOf(atlas) {
    var value = atlas.maxPerRegion;
    return typeof value === 'number' && isFinite(value) && value >= 0
      ? Math.floor(value) : 2;
  }
  function placeOf(id) {
    return (D.places || []).filter(function (p) { return p.id === id; })[0] || null;
  }
  function placeLevelOf(id) {
    var p = placeOf(id);
    return p ? (asInt(p.level, 0) || 0) : 0;
  }
  function ancestorWithLevel(id, level) {
    var p = placeOf(id);
    var seen = {};
    while (p && p.parent && !seen[p.parent]) {
      seen[p.parent] = true;
      p = placeOf(p.parent);
      if (p && asInt(p.level, 0) === level) return p;
    }
    return null;
  }
  function childCountOf(id) {
    return (D.places || []).filter(function (p) { return p.parent === id; }).length;
  }

  /* 自动配图的素材候选，按名称特征与地点等级选择。 */
  function autoStampFor(node) {
    if (!node || node.unknown || node.stamp === false) return null;
    var place = placeOf(node.place) || {};
    var name = String(place.name || node.label || '');
    var rank = asInt(node.rank, 0) || 0;
    var pool = MAP.assets || {};
    function pick(id) { return pool[id] ? { asset: id, w: null } : null; }
    if (/渡|港|埠|码头|船/.test(name)) return pick('arch_dock_01') || pick('arch_bridge_01');
    if (/岛|屿|礁/.test(name)) {
      return rank === 3 ? (pick('geo_l3_island_reef_01') || pick('geo_l3_island_rock_01'))
                        : (pick('geo_l3_island_rock_01') || pick('geo_l3_island_reef_01'));
    }
    if (place.branch === 'ocean' && /山|峰|崖|岭/.test(name)) return pick('terrain_peak_01');
    var kind = (mapLayout().atlas && mapLayout().atlas.markers || {})[node.place];
    if (/宗|门|观|寺|殿|府/.test(name)) return pick('arch_sect_gate_01') || pick('arch_city_wall_01');
    if (/秘|洞|谷|渊|境/.test(name)) return pick('arch_cave_01') || pick('geo_l3_island_rock_01');
    if (kind === 'sect') return pick('arch_sect_gate_01');
    if (kind === 'secret') return pick('arch_cave_01');
    if (/村|寨|集|乡/.test(name)) return pick('arch_village_01');
    if (/堡|镇|街/.test(name) || rank === 3) return pick('arch_village_01') || pick('arch_city_wall_01');
    if (rank === 1) return pick('arch_city_wall_01');
    return pick('arch_village_01');
  }

  /* 自动条目的宽度：按 rank 与层级缩放，显式条目维持自身 w。 */
  function stampWidthOf(node, base) {
    var rank = asInt(node.rank, 0) || 0;
    var rankScale = rank === 1 ? 1.1 : (rank === 3 ? 0.85 : 1);
    var levelScale = placeLevelOf(node.place) === 4 ? 0.62 : 1;
    var w = typeof base === 'number' ? base : (STAMP_DEFAULTS[
      (MAP.assets[base && base.asset] || {}).type] || 8);
    return w * rankScale * levelScale;
  }

  /* 碰撞足迹：世界坐标下的矩形尺寸，与视口缩放无关。 */
  function stampFootprint(w) {
    return { w: w + 0.3, h: w * 3.03 + 0.9 };
  }

  /* 生成主图印记清单：显式优先，自动条目按策略、上限与优先级补齐。 */
  function planStamps(layout, visible) {
    var atlas = layout.atlas || {};
    var policy = stampPolicyOf(atlas);
    var explicit = (atlas.stamps || []).slice();
    var taken = {};
    explicit.forEach(function (s) { if (s.attach) taken[s.attach] = true; });
    if (policy === 'none') return explicit;

    var groups = {};
    var candidates = [];
    visible.forEach(function (node) {
      if (taken[node.place] || node.stamp === false || node.unknown) return;
      var level = placeLevelOf(node.place);
      var landmark = level === 3 && !ancestorWithLevel(node.place, 3);
      var container = landmark && childCountOf(node.place) > 0;
      if (policy === 'all') {
        if (!autoStampFor(node)) return;
        candidates.push({ node: node, level: level, parentL2: null, auto: true });
        return;
      }
      if (!landmark || (policy === 'containers' && !container)) return;
      var chosen = autoStampFor(node);
      if (!chosen) return;
      var root = ancestorWithLevel(node.place, 2);
      var key = root ? root.id : node.place;
      var forced = ((placeOf(node.place) || {}).attrs || {}).mainStamp === true;
      candidates.push({
        node: node, level: level, parentL2: key, auto: true,
        choice: chosen, forced: forced,
        rank: asInt(node.rank, 0) || 0,
        kids: childCountOf(node.place),
        first: asInt((placeOf(node.place) || {}).first_ch, 9999) || 9999
      });
    });

    function priority(a, b) {
      return (a.rank === 1 ? 0 : 1) - (b.rank === 1 ? 0 : 1)
        || (b.kids > 0 ? 1 : 0) - (a.kids > 0 ? 1 : 0)
        || a.first - b.first
        || (a.node.place < b.node.place ? -1 : a.node.place > b.node.place ? 1 : 0);
    }
    var out = explicit.slice();
    if (policy === 'all') {
      candidates.forEach(function (c) {
        var choice = autoStampFor(c.node);
        out.push({ asset: choice.asset, attach: c.node.place,
                   w: stampWidthOf(c.node, null), auto: true,
                   footprint: stampFootprint(stampWidthOf(c.node, null)) });
      });
      return out;
    }
    var used = {};
    explicit.forEach(function (s) {
      if (!s.attach || !ancestorWithLevel(s.attach, 2)) return;
      var root = ancestorWithLevel(s.attach, 2);
      used[root.id] = (used[root.id] || 0) + 1;
    });
    var byGroup = {};
    candidates.forEach(function (c) {
      (byGroup[c.parentL2] = byGroup[c.parentL2] || []).push(c);
    });
    Object.keys(byGroup).forEach(function (key) {
      var free = Math.max(0, maxPerRegionOf(atlas) - (used[key] || 0));
      byGroup[key].sort(priority).slice(0, free).forEach(function (c) {
        var w = stampWidthOf(c.node, c.choice.w ||
          (STAMP_DEFAULTS[(MAP.assets[c.choice.asset] || {}).type] || 8));
        out.push({ asset: c.choice.asset, attach: c.node.place,
                   w: w, auto: true, footprint: stampFootprint(w) });
      });
    });
    return out;
  }

  function drawMap() {
    var size = mapCanvasSize();
    if (!size) return;
    var ctx = $('mapCanvas').getContext('2d');
    ctx.setTransform(size.ratio, 0, 0, size.ratio, 0, 0);
    ctx.clearRect(0, 0, size.width, size.height);
    var layout = mapLayout();
    MAP.drawn = [];
    if (!layout) return;

    var atlas = layout.atlas || {};
    var palette = Object.assign({}, PALETTE, atlas.palette || {});

    /* 纸底 */
    var paper = MAP.images.ui_paper_ornate;
    if (paper && paper.complete) {
      ctx.globalAlpha = 0.5;
      ctx.drawImage(paper, 0, 0, size.width, size.height);
      ctx.globalAlpha = 1;
    } else {
      ctx.fillStyle = palette.paper;
      ctx.fillRect(0, 0, size.width, size.height);
    }

    /* 区域面 */
    (layout.regions || []).forEach(function (region) {
      if (MAP.layer && region.layer && region.layer !== MAP.layer) return;
      var polygon = region.polygon || [];
      if (polygon.length < 3) return;
      ctx.beginPath();
      polygon.forEach(function (point, i) {
        var p = toCanvas(point, size);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.closePath();
      if (region.shape === 'sea') {
        ctx.fillStyle = 'rgba(110, 142, 150, .28)';
      } else if (region.shape === 'void') {
        ctx.fillStyle = 'rgba(59, 51, 42, .22)';
      } else {
        ctx.fillStyle = 'rgba(166, 106, 69, .08)';
      }
      ctx.fill();
      if (region.shape !== 'land') {
        ctx.strokeStyle = palette.ink;
        ctx.globalAlpha = 0.35;
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }
    });

    /* 势力面 */
    if (MAP.political) {
      (layout.political_regions || []).forEach(function (region) {
        if (MAP.layer && region.layer && region.layer !== MAP.layer) return;
        var polygon = region.polygon;
        if (!Array.isArray(polygon) || polygon.length < 3) return;
        ctx.beginPath();
        polygon.forEach(function (point, i) {
          var p = toCanvas(point, size);
          if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
        });
        ctx.closePath();
        ctx.fillStyle = region.color || palette.accent;
        ctx.globalAlpha = typeof region.opacity === 'number' ? region.opacity : 0.16;
        ctx.fill();
        ctx.globalAlpha = 1;
      });
    }

    /* 地形 */
    var terrain = layout.terrain || {};
    var ridgeAsset = MAP.images.terrain_ridge_01;
    var useStamps = atlas.terrainStamps !== false && ridgeAsset && ridgeAsset.complete;
    (terrain.ridges || []).forEach(function (ridge) {
      var points = ridge.points || [];
      if (points.length < 2) return;
      ctx.beginPath();
      points.forEach(function (point, i) {
        var p = toCanvas(point, size);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.strokeStyle = useStamps ? 'rgba(59,51,42,.35)' : palette.ink;
      ctx.lineWidth = (ridge.width || 2) * MAP.scale;
      ctx.lineCap = 'round';
      ctx.stroke();
    });
    (terrain.rivers || []).forEach(function (river) {
      var points = river.points || [];
      if (points.length < 2) return;
      ctx.beginPath();
      catmullRom(points).forEach(function (point, i) {
        var p = toCanvas(point, size);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.strokeStyle = palette.water;
      ctx.lineWidth = (river.width || 2) * MAP.scale;
      ctx.stroke();
    });
    (terrain.lakes || []).forEach(function (lake) {
      var polygon = lake.polygon || [];
      if (polygon.length < 3) return;
      ctx.beginPath();
      polygon.forEach(function (point, i) {
        var p = toCanvas(point, size);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.closePath();
      ctx.fillStyle = 'rgba(110, 142, 150, .45)';
      ctx.fill();
    });
    (terrain.islets || []).forEach(function (islet) {
      if (!islet || typeof islet !== 'object') return;
      var p = toCanvas([islet.x, islet.y], size);
      ctx.beginPath();
      ctx.arc(p.x, p.y, (islet.r || 1) * MAP.scale, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(166, 106, 69, .35)';
      ctx.fill();
    });

    /* 路线 */
    var nodeByPlace = {};
    (layout.nodes || []).forEach(function (node) { nodeByPlace[node.place] = node; });
    (layout.routes || []).forEach(function (route) {
      var from = nodeByPlace[route.s], to = nodeByPlace[route.t];
      if (!from || !to) return;
      var points = (route.curve && route.curve.length)
        ? route.curve : [[from.x, from.y], [to.x, to.y]];
      ctx.beginPath();
      catmullRom(points).forEach(function (point, i) {
        var p = toCanvas(point, size);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.strokeStyle = palette.route;
      ctx.setLineDash(route.kind === 'portal' ? [4, 4] : []);
      ctx.lineWidth = 1.6 * MAP.scale;
      ctx.stroke();
      ctx.setLineDash([]);
      if (route.label) {
        var mid = toCanvas(points[Math.floor(points.length / 2)], size);
        ctx.fillStyle = palette.route;
        ctx.font = '11px ' + getComputedStyle(document.body).fontFamily;
        ctx.textAlign = 'center';
        ctx.fillText(route.label, mid.x, mid.y - 6);
      }
    });

    /* 景物 */
    var visible = visibleNodes(layout);
    var visibleIds = {};
    visible.forEach(function (node) { visibleIds[node.place] = true; });
    var stamps = planStamps(layout, visible).sort(function (a, b) {
      return (a.order || 0) - (b.order || 0);
    });
    stamps.forEach(function (stamp) {
      if (stamp.attach && !visibleIds[stamp.attach]) return;
      if (!stamp.attach && stamp.layer && MAP.layer && stamp.layer !== MAP.layer) return;
      var image = MAP.images[stamp.asset];
      if (!image || !image.complete) return;
      var anchor = stamp.attach ? nodeByPlace[stamp.attach] : null;
      var base = anchor ? [anchor.x, anchor.y] : [stamp.x, stamp.y];
      if (!base || base[0] === undefined) return;
      var point = toCanvas(base, size);
      var widthPct = stamp.w || 8;
      var width = (widthPct / 100) * size.width * MAP.scale * (stamp.attach ? 1.4 : 1);
      var ratio = image.height / image.width;
      var height = width * ratio;
      var pivot = stamp.anchor === 'center' ? [0.5, 0.5]
        : (MAP.assets[stamp.asset] && MAP.assets[stamp.asset].pivot) || [0.5, 0.875];
      var offsetY = (stamp.offsetY || 0) / 100 * size.height * MAP.scale;
      ctx.save();
      ctx.translate(point.x, point.y + offsetY);
      if (stamp.rotation) ctx.rotate(stamp.rotation * Math.PI / 180);
      if (stamp.flip) ctx.scale(-1, 1);
      ctx.globalAlpha = typeof stamp.opacity === 'number' ? stamp.opacity : 0.86;
      ctx.drawImage(image, -width * pivot[0], -height * pivot[1], width, height);
      ctx.restore();
    });

    /* 节点标记与标签 */
    visible.forEach(function (node) {
      var point = toCanvas([node.x, node.y], size);
      var kind = (atlas.markers || {})[node.place] || 'place';
      if (kind !== 'none') {
        drawMarker(ctx, kind, point.x, point.y, 4 + (node.rank === 1 ? 2 : 0), palette.ink);
      }
      MAP.drawn.push({ kind: 'place', id: node.place, x: point.x, y: point.y, r: 12 });
      if (node.label === false) return;
      var show = node.rank === 1 || MAP.scale >= 1.25 * (node.rank || 1);
      if (!show) return;
      ctx.fillStyle = palette.ink;
      ctx.font = (node.rank === 1 ? '13px ' : '12px ') + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'center';
      ctx.fillText(placeName(node.place), point.x, point.y + 20);
    });

    /* 区域名 */
    (layout.regions || []).forEach(function (region) {
      if (MAP.layer && region.layer && region.layer !== MAP.layer) return;
      var polygon = region.polygon || [];
      if (polygon.length < 3 || !region.name) return;
      var anchor = region.label_at || polygonCentroid(polygon);
      var point = toCanvas(anchor, size);
      ctx.fillStyle = palette.ink;
      ctx.globalAlpha = 0.55;
      ctx.font = '600 14px ' + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'center';
      ctx.fillText(region.name, point.x, point.y);
      ctx.globalAlpha = 1;
    });

    /* 题签、印章、罗盘、声明 */
    var title = atlas.title;
    if (title && title.text) {
      var tpoint = toCanvas([title.x || 4, title.y || 9], size);
      ctx.fillStyle = palette.ink;
      ctx.font = '600 ' + ((title.size || 3) * size.height / 100) + 'px ' +
        getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'left';
      if (title.direction === 'vertical') {
        var chars = String(title.text).split('');
        var step = (title.size || 3) * size.height / 100 * 1.15;
        chars.forEach(function (ch, i) {
          ctx.fillText(ch, tpoint.x, tpoint.y + step * (i + 1));
        });
      } else {
        ctx.fillText(title.text, tpoint.x, tpoint.y);
      }
    }
    var seal = atlas.seal;
    if (seal && seal.ch) {
      var spoint = toCanvas([seal.x !== undefined ? seal.x : 4,
                             seal.y !== undefined ? seal.y : 20], size);
      var box = (seal.size || 2.5) * size.height / 100;
      ctx.save();
      ctx.translate(spoint.x + box / 2, spoint.y + box / 2);
      if (seal.angle) ctx.rotate(seal.angle);
      ctx.fillStyle = palette.seal;
      ctx.fillRect(-box / 2, -box / 2, box, box);
      ctx.fillStyle = '#FBF3E6';
      ctx.font = '600 ' + (box * 0.7) + 'px ' + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(seal.ch).slice(0, 1), 0, 0);
      ctx.restore();
      ctx.textBaseline = 'alphabetic';
    }
    var compass = atlas.compass;
    if (compass !== false && compass) {
      var cpoint = toCanvas([compass.x || 8, compass.y || 88], size);
      var radius = (compass.size || 6) * size.height / 200;
      ctx.save();
      ctx.globalAlpha = typeof compass.opacity === 'number' ? compass.opacity : 0.4;
      ctx.strokeStyle = palette.ink;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cpoint.x, cpoint.y, radius, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(cpoint.x, cpoint.y - radius);
      ctx.lineTo(cpoint.x + radius * 0.25, cpoint.y);
      ctx.lineTo(cpoint.x, cpoint.y + radius * 0.6);
      ctx.lineTo(cpoint.x - radius * 0.25, cpoint.y);
      ctx.closePath();
      ctx.fillStyle = palette.ink;
      ctx.fill();
      ctx.restore();
    }
    var disclaimer = atlas.disclaimer;
    if (disclaimer && disclaimer.text) {
      var dpoint = toCanvas([disclaimer.x || 2, disclaimer.y || 96], size);
      ctx.fillStyle = palette.ink;
      ctx.globalAlpha = 0.6;
      ctx.font = '11px ' + getComputedStyle(document.body).fontFamily;
      ctx.textAlign = 'left';
      ctx.fillText(disclaimer.text, dpoint.x, dpoint.y);
      ctx.globalAlpha = 1;
    }
  }

  function renderMap() {
    var layout = mapLayout();
    var fallback = $('mapFallback');
    if (!layout) {
      fallback.hidden = false;
      clear(fallback);
      fallback.appendChild(el('div', '', '这本书还没有地图布局数据（spatial.json 的 map_layout）'));
      $('mapNote').textContent = '';
      $('mapFooter').textContent = '';
      return;
    }
    fallback.hidden = true;
    $('mapNote').textContent = layout.note || '';

    var layerSel = $('mapLayerSel');
    var currentLayer = layerSel.value;
    clear(layerSel);
    layerSel.appendChild(new Option('全部层', ''));
    var layers = {};
    (layout.regions || []).forEach(function (region) { if (region.layer) layers[region.layer] = true; });
    (layout.nodes || []).forEach(function (node) { if (node.layer) layers[node.layer] = true; });
    Object.keys(layers).forEach(function (id) {
      layerSel.appendChild(new Option(placeName(id), id));
    });
    layerSel.value = currentLayer;
    MAP.layer = layerSel.value;

    var sliceSel = $('mapSliceSel');
    var currentSlice = sliceSel.value;
    clear(sliceSel);
    sliceSel.appendChild(new Option('全部时态', ''));
    (layout.time_slices || []).forEach(function (slice) {
      sliceSel.appendChild(new Option(slice.label || ('第 ' + slice.ch + ' 章'), String(slice.ch)));
    });
    sliceSel.value = currentSlice;
    MAP.slice = sliceSel.value;

    var levels = D._mapLevels || {};
    var footer = [];
    if (levels.global) footer.push('全局 ' + levels.global);
    if (levels.layers) footer.push('层 ' + JSON.stringify(levels.layers));
    if (layout.canvas) footer.push('画布 ' + layout.canvas.join('×'));
    $('mapFooter').textContent = footer.join(' · ');

    renderMapLegend();
    renderMapTray();
    drawMap();
  }

  function renderMapLegend() {
    var box = $('mapLegend');
    clear(box);
    box.appendChild(el('div', 'sec-title', '图例'));
    [['city', '城 / 镇 / 村'], ['sect', '宗门 / 殿 / 观'], ['secret', '秘境 / 洞府'],
     ['place', '普通地点']].forEach(function (row) {
      var line = el('div', 'lg-line');
      var swatch = el('span', 'lg-swatch');
      swatch.style.background = PALETTE.ink;
      line.appendChild(swatch);
      line.appendChild(el('span', 'n', row[1]));
      box.appendChild(line);
    });
    var layout = mapLayout() || {};
    var regions = layout.regions || [];
    if (regions.length) {
      box.appendChild(el('div', 'sec-title', '区域'));
      regions.forEach(function (region) {
        var line = el('div', 'lg-line');
        var swatch = el('span', 'lg-swatch');
        swatch.style.background = region.shape === 'sea' ? PALETTE.water
          : (region.shape === 'void' ? PALETTE.ink : PALETTE.accent);
        line.appendChild(swatch);
        line.appendChild(el('span', 'n', region.name || region.id));
        box.appendChild(line);
      });
    }
  }

  function renderMapTray() {
    var head = $('mapTrayHead');
    var body = $('mapTrayBody');
    clear(head); clear(body);
    var layout = mapLayout() || {};
    var nodes = visibleNodes(layout);
    head.appendChild(document.createTextNode('可见地点 ' + nodes.length + ' 个'));
    nodes.forEach(function (node) {
      var chip = el('span', 'chip', placeName(node.place));
      chip.addEventListener('click', function () { showPlace(node.place); });
      body.appendChild(chip);
    });
  }

  function bindMap() {
    var canvas = $('mapCanvas');
    canvas.addEventListener('mousedown', function (event) {
      var rect = canvas.getBoundingClientRect();
      var x = event.clientX - rect.left, y = event.clientY - rect.top;
      var hit = null;
      MAP.drawn.forEach(function (item) {
        var dx = x - item.x, dy = y - item.y;
        if (dx * dx + dy * dy <= item.r * item.r) hit = item;
      });
      MAP.drag = { x: event.clientX, y: event.clientY, hit: hit, moved: false };
      canvas.classList.add('dragging');
    });
    window.addEventListener('mousemove', function (event) {
      if (!MAP.drag) return;
      var dx = event.clientX - MAP.drag.x, dy = event.clientY - MAP.drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) MAP.drag.moved = true;
      MAP.drag.x = event.clientX; MAP.drag.y = event.clientY;
      MAP.offsetX += dx; MAP.offsetY += dy;
      drawMap();
    });
    window.addEventListener('mouseup', function () {
      if (MAP.drag && MAP.drag.hit && !MAP.drag.moved) {
        showPlace(MAP.drag.hit.id);
      }
      MAP.drag = null;
      canvas.classList.remove('dragging');
    });
    canvas.addEventListener('wheel', function (event) {
      event.preventDefault();
      var factor = event.deltaY < 0 ? 1.1 : 0.9;
      MAP.scale = Math.max(0.4, Math.min(5, MAP.scale * factor));
      $('mapZoomValue').textContent = Math.round(MAP.scale * 100) + '%';
      drawMap();
    }, { passive: false });

    $('mapLayerSel').addEventListener('change', function () {
      MAP.layer = this.value; renderMap();
    });
    $('mapSliceSel').addEventListener('change', function () {
      MAP.slice = this.value; renderMap();
    });
    $('mapPoliticalToggle').addEventListener('change', function () {
      MAP.political = this.checked; drawMap();
    });
    $('mapZoom').addEventListener('click', function () {
      MAP.scale = 1; MAP.offsetX = 0; MAP.offsetY = 0;
      $('mapZoomValue').textContent = '100%';
      drawMap();
    });
    $('mapZoomIn').addEventListener('click', function () {
      MAP.scale = Math.min(5, MAP.scale * 1.15);
      $('mapZoomValue').textContent = Math.round(MAP.scale * 100) + '%';
      drawMap();
    });
    $('mapZoomOut').addEventListener('click', function () {
      MAP.scale = Math.max(0.4, MAP.scale / 1.15);
      $('mapZoomValue').textContent = Math.round(MAP.scale * 100) + '%';
      drawMap();
    });
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-map-mode]'), function (button) {
        button.addEventListener('click', function () {
          Array.prototype.forEach.call(
            document.querySelectorAll('[data-map-mode]'), function (other) {
              other.classList.remove('on');
            });
          button.classList.add('on');
          MAP.mode = button.getAttribute('data-map-mode');
          drawMap();
        });
      });
    $('mapEditToggle').addEventListener('click', function () {
      var on = $('mapEditSave').hidden;
      $('mapEditSave').hidden = !on;
      $('mapEditReset').hidden = !on;
      $('mapInspector').hidden = !on;
    });
    $('mapDetailClose').addEventListener('click', function () {
      $('mapDrawer').hidden = true;
    });
  }

  /* ------------------------------------------------------------------ 搜索 */

  function searchAll(term) {
    var needle = String(term || '').trim().toLowerCase();
    var panel = $('searchPanel');
    clear(panel);
    if (!needle) { panel.hidden = true; return; }
    var rows = [];
    (D.entities || []).forEach(function (entity) {
      var hay = [entity.name].concat(entity.aliases || []).join(' ').toLowerCase();
      if (hay.indexOf(needle) >= 0) rows.push({ kind: 'entity', id: entity.id,
        name: entity.name, desc: entity.desc || '' });
    });
    (D.places || []).forEach(function (place) {
      if (String(place.name || '').toLowerCase().indexOf(needle) >= 0) {
        rows.push({ kind: 'place', id: place.id, name: place.name, desc: place.desc || '' });
      }
    });
    (D.foreshadows || []).forEach(function (item) {
      if (String(item.content || '').toLowerCase().indexOf(needle) >= 0) {
        rows.push({ kind: 'foreshadow', id: item.id, name: item.content, desc: '第 ' + item.plant_ch + ' 章' });
      }
    });
    panel.hidden = false;
    if (!rows.length) { panel.appendChild(el('div', 'sp-empty', '没有匹配项')); return; }
    rows.slice(0, 40).forEach(function (row) {
      var line = el('div', 'sp-row');
      line.appendChild(el('span', 'k', row.kind === 'entity' ? '实体'
        : (row.kind === 'place' ? '地点' : '伏笔')));
      line.appendChild(el('span', 'n', row.name || row.id));
      line.appendChild(el('span', 'd', row.desc));
      line.addEventListener('click', function () {
        panel.hidden = true;
        if (row.kind === 'entity') showEntity(row.id);
        else if (row.kind === 'place') showPlace(row.id);
        else setView('foreshadow');
      });
      panel.appendChild(line);
    });
  }

  /* ------------------------------------------------------------------ 路由 */

  var RENDERERS = {
    home: renderHome, graph: renderGraph, wiki: renderWiki, geo: renderGeo,
    map: renderMap, power: renderPower, rhythm: renderRhythm, realms: renderRealms,
    foreshadow: renderForeshadow, anomalies: renderAnomalies
  };

  function refresh() {
    FULL = SOURCE;
    var meta = readerMeta(FULL, null);
    CHAPTER_MAX = meta.chapter_max;
    ANALYZED = meta.analyzed_ch;
    TOTAL_CHAPTERS = meta.total_chapters;
    CUTOFF = Math.max(1, Math.min(CUTOFF || CHAPTER_MAX, CHAPTER_MAX));
    D = cutForReader(FULL, CUTOFF, SAFETY === 'raw' ? false : SAFETY);
    rebuildIndexes();
    renderHead();
    renderReader();
    fillGroupFilter();
  }

  function setView(name) {
    if (!RENDERERS[name]) name = 'home';
    CURRENT_VIEW = name;
    Array.prototype.forEach.call(document.querySelectorAll('.tab'), function (tab) {
      tab.classList.toggle('on', tab.getAttribute('data-view') === name);
    });
    var sections = ['home', 'stage', 'wiki', 'geo', 'map', 'power', 'rhythm',
                    'realms', 'foreshadow', 'anomalies'];
    sections.forEach(function (id) {
      var node = $(id);
      if (!node) return;
      var target = (name === 'graph') ? 'stage' : name;
      node.hidden = id !== target;
    });

    var loading = $('viewLoading');
    loading.hidden = false;
    ensureDomains(VIEW_DOMAINS[name] || []).then(function () {
      loading.hidden = true;
      refresh();
      RENDERERS[name]();
    }).catch(function (error) {
      loading.hidden = true;
      var root = $(name === 'graph' ? 'stage' : name);
      if (root) { clear(root); root.appendChild(el('div', 'muted', String(error.message || error))); }
    });
  }

  /* ------------------------------------------------------------------ 启动 */

  function bindChrome() {
    Array.prototype.forEach.call(document.querySelectorAll('.tab'), function (tab) {
      tab.addEventListener('click', function () {
        setView(tab.getAttribute('data-view'));
      });
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-power-scope]'), function (button) {
      button.addEventListener('click', function () {
        Array.prototype.forEach.call(document.querySelectorAll('[data-power-scope]'), function (other) {
          other.classList.remove('on');
        });
        button.classList.add('on');
        renderPower();
      });
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-home-view]'), function (card) {
      card.addEventListener('click', function () {
        setView(card.getAttribute('data-home-view'));
      });
    });
    if ($('homeGraph')) {
      $('homeGraph').addEventListener('click', function () { setView('graph'); });
    }
    $('panelClose').addEventListener('click', closePanel);
    $('search').addEventListener('input', function () {
      var term = this.value;
      ensureDomains(ALL_DOMAINS).then(function () {
        refresh();
        searchAll(term);
      });
    });
    document.addEventListener('click', function (event) {
      if (!event.target.closest || !event.target.closest('#searchPanel')) return;
      if (event.target.closest('.search')) return;
    });
    $('cutoff').addEventListener('input', function () {
      CUTOFF = parseInt(this.value, 10) || 1;
      refresh();
      RENDERERS[CURRENT_VIEW]();
    });
    $('cutoffPrev').addEventListener('click', function () {
      CUTOFF = Math.max(1, CUTOFF - 10);
      refresh(); RENDERERS[CURRENT_VIEW]();
    });
    $('cutoffNext').addEventListener('click', function () {
      CUTOFF = Math.min(CHAPTER_MAX, CUTOFF + 10);
      refresh(); RENDERERS[CURRENT_VIEW]();
    });
    $('cutoffAll').addEventListener('click', function () {
      CUTOFF = ANALYZED;
      refresh(); RENDERERS[CURRENT_VIEW]();
    });
    $('safetyToggle').addEventListener('click', function () {
      var next = (SAFETY_MODES.indexOf(SAFETY) + 1) % SAFETY_MODES.length;
      SAFETY = SAFETY_MODES[next];
      this.textContent = SAFETY_LABEL[SAFETY];
      refresh(); RENDERERS[CURRENT_VIEW]();
    });
    $('safetyToggle').textContent = SAFETY_LABEL[SAFETY];
    window.addEventListener('resize', function () {
      if (CURRENT_VIEW === 'graph') drawGraph();
      if (CURRENT_VIEW === 'map') drawMap();
    });
  }

  function start() {
    bindChrome();
    bindGraph();
    bindMap();
    if (LAZY) applySlices();
    refresh();
    loadAssetImages();
    var initial = (location.hash || '').replace(/^#/, '');
    setView(RENDERERS[initial] ? initial : 'home');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
