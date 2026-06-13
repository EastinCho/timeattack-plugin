"use strict";
// 타임어택 이미지 생성기 — 고도화 버전
// 1. "템플릿" 섹션 안에서 product-image-N이 N개인 프레임을 찾음
// 2. 그 프레임을 복제하고, CSV 기반으로 텍스트/이미지 주입
// 3. 복제본은 현재 페이지의 viewport 중앙에 배치

figma.showUI(__html__, { width: 440, height: 700, themeColors: true });

const TEMPLATE_SECTION_NAME = '템플릿';
const STATE_KEY = 'timeattack-state';

// ───────── 공통 유틸 ─────────

function describeError(e) {
    if (e && typeof e === 'object' && typeof e.message === 'string') return e.message;
    if (typeof e === 'string') return e;
    try { return JSON.stringify(e); } catch (x) { return String(e); }
}

function reportError(message) {
    figma.notify(message, { error: true });
    figma.ui.postMessage({ type: 'error', message });
}

function reportProgress(message) {
    figma.ui.postMessage({ type: 'progress', message });
}

function formatNumber(raw) {
    const digits = (raw || '').replace(/[^\d]/g, '');
    if (!digits) return '';
    // Figma 플러그인 JS는 Intl locale이 제한적이라 toLocaleString이 쉼표를 안 찍을 수 있음 — 수동 천단위 쉼표
    return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function ensureWon(s) {
    const t = (s || '').trim();
    if (!t) return '';
    if (t.endsWith('원')) return t;
    return t + '원';
}

function normalizeImageUrl(url) {
    if (!url) return '';
    if (url.startsWith('//')) return 'https:' + url;
    if (url.startsWith('/')) return 'https://www.idus.com' + url;
    return url;
}

// ───────── 이벤트 날짜 유틸 ─────────

const WEEKDAYS_KO = ['일', '월', '화', '수', '목', '금', '토'];

// "YYYY-MM-DD" → "M/D(요일)"
function formatEventDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((iso || '').trim());
    if (!m) return '';
    const y = parseInt(m[1], 10);
    const month = parseInt(m[2], 10);
    const day = parseInt(m[3], 10);
    const date = new Date(y, month - 1, day);
    if (isNaN(date.getTime())) return '';
    return `${month}/${day}(${WEEKDAYS_KO[date.getDay()]})`;
}

// 노드 텍스트 안의 "M/D(요일)" 패턴을 모두 formatted로 치환. 주변 고정 문구 보존.
// 패턴 없으면 null 반환.
function replaceEventDatePatterns(currentText, formatted) {
    if (!formatted) return null;
    const pattern = /\d{1,2}\/\d{1,2}\s*\((일|월|화|수|목|금|토)\)/g;
    if (!pattern.test(currentText)) return null;
    return currentText.replace(/\d{1,2}\/\d{1,2}\s*\((일|월|화|수|목|금|토)\)/g, formatted);
}

// ───────── 템플릿 섹션 찾기 ─────────

async function findTemplateFrame(productCount) {
    await figma.loadAllPagesAsync();
    const targetName = `템플릿(${productCount})`;
    for (const page of figma.root.children) {
        const sections = page.findAll((n) => n.type === 'SECTION' && n.name === TEMPLATE_SECTION_NAME);
        for (const section of sections) {
            // 템플릿(N)은 SECTION일 수도, FRAME일 수도 있음 — 둘 다 허용
            const matches = section.findAll((n) => (n.type === 'SECTION' || n.type === 'FRAME') && n.name === targetName);
            if (matches.length > 0) return matches[0];
        }
    }
    return null;
}

// ───────── 이미지 적용 ─────────

async function loadImageFromUrl(url) {
    // idus CDN은 _1080/_720/_400 등 리사이즈 변형 지원. 원본이 Figma 한계(4096px) 넘으면 단계 fallback.
    function withSizeSuffix(u, size) {
        return u.replace(/(\.(jpe?g|png|webp))$/i, `_${size}$1`);
    }
    async function tryFetch(u) {
        const res = await fetch(u);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const buf = await res.arrayBuffer();
        return figma.createImage(new Uint8Array(buf));
    }
    const candidates = [url];
    if (/\.(jpe?g|png|webp)$/i.test(url) && !/_\d+\.(jpe?g|png|webp)$/i.test(url)) {
        candidates.push(withSizeSuffix(url, 1080), withSizeSuffix(url, 720));
    }
    let lastErr = null;
    for (const u of candidates) {
        try {
            return { image: await tryFetch(u), error: null };
        } catch (e) {
            lastErr = e;
            const msg = (e && e.message) ? e.message : String(e);
            // "too large"가 아니면 다음 후보 시도해도 의미 없음 (네트워크/404 등)
            if (!/too large/i.test(msg)) break;
        }
    }
    console.error(`이미지 로드 실패: ${url}`, lastErr);
    return { image: null, error: (lastErr && lastErr.message) ? lastErr.message : String(lastErr) };
}

function resolveImageTarget(node) {
    const isMask = 'isMask' in node && node.isMask === true;
    if (isMask) return null;
    if ('children' in node && node.children.length > 0) {
        for (const c of node.children) {
            const r = resolveImageTarget(c);
            if (r) return r;
        }
    }
    if ('fills' in node) {
        const fills = node.fills;
        if (fills !== figma.mixed) return node;
    }
    return null;
}

function applyImageToNode(node, imageHash) {
    if (!('fills' in node)) return false;
    try {
        node.fills = [
            { type: 'IMAGE', imageHash, scaleMode: 'FILL' },
        ];
        return true;
    } catch (e) {
        console.error(`이미지 적용 실패 (${node.name}):`, e);
        return false;
    }
}

// ───────── 텍스트 적용 ─────────

async function loadFontsForNode(node) {
    const toLoad = [];
    const seen = new Set();
    const push = (f) => {
        if (!f || !f.family) return;
        const key = `${f.family}|${f.style}`;
        if (!seen.has(key)) { seen.add(key); toLoad.push(f); }
    };
    if (node.characters.length > 0) {
        const fonts = node.getRangeAllFontNames(0, node.characters.length);
        for (const f of fonts) push(f);
    }
    const nodeFont = node.fontName;
    if (nodeFont !== figma.mixed) push(nodeFont);
    for (const f of toLoad) {
        try {
            await figma.loadFontAsync(f);
        } catch (e) {
            throw new Error(`폰트 누락: "${f.family} ${f.style}"`);
        }
    }
}

async function setTextNode(node, value) {
    await loadFontsForNode(node);
    node.characters = value;
}

function replaceLastNumberSequence(currentText, newValue) {
    if (!newValue) return null;
    const srcMatch = /\d[\d,]*/.exec(newValue);
    if (!srcMatch) return null;
    const newNumber = srcMatch[0];
    const pattern = /\d[\d,]*/g;
    let last = null;
    let m;
    while ((m = pattern.exec(currentText)) !== null) last = m;
    if (!last) return null;
    return currentText.slice(0, last.index) + newNumber + currentText.slice(last.index + last[0].length);
}

function applyStrikethroughToPrice(node, priceFormatted) {
    if (!priceFormatted) return;
    const target = priceFormatted.trim();
    const text = node.characters;
    const idx = text.lastIndexOf(target);
    try {
        if (idx >= 0) {
            node.setRangeTextDecoration(idx, idx + target.length, 'STRIKETHROUGH');
        } else {
            node.textDecoration = 'STRIKETHROUGH';
        }
    } catch (e) {
        // 무시 (텍스트는 들어가 있음)
    }
}

// ───────── 메인 플로우 ─────────

// root 안에 products + eventDate를 모두 주입. runGenerateSection/runUpdateContent 둘 다 사용.
async function applyProductsToRoot(root, products, eventDateIso, log) {
    let textApplied = 0;
    let imageApplied = 0;

    const findInClone = (name) => root.findAll((n) => n.name === name);

    const setNamedText = async (nodeName, value) => {
        const nodes = findInClone(nodeName);
        if (nodes.length === 0) { log.push(`- ${nodeName}: 노드 없음`); return; }
        if (!value) { log.push(`- ${nodeName}: 값 비어있어 스킵`); return; }
        for (const node of nodes) {
            if (node.type !== 'TEXT') continue;
            try {
                await setTextNode(node, value);
                textApplied++;
                log.push(`✓ ${nodeName} → ${value}`);
            } catch (e) {
                log.push(`✗ ${nodeName}: ${describeError(e)}`);
            }
        }
    };

    const setNamedTextNumeric = async (nodeName, value) => {
        const nodes = findInClone(nodeName);
        if (nodes.length === 0) { log.push(`- ${nodeName}: 노드 없음`); return; }
        if (!value) { log.push(`- ${nodeName}: 값 비어있어 스킵`); return; }
        for (const node of nodes) {
            if (node.type !== 'TEXT') continue;
            const replaced = replaceLastNumberSequence(node.characters, value);
            const finalText = replaced !== null && replaced !== undefined ? replaced : value;
            try {
                await setTextNode(node, finalText);
                textApplied++;
                log.push(`✓ ${nodeName} → ${finalText}`);
            } catch (e) {
                log.push(`✗ ${nodeName}: ${describeError(e)}`);
            }
        }
    };

    for (const p of products) {
        // 1. 작품명
        await setNamedText(`product-name-${p.index}`, p.name);

        // 2. 옵션 (별도 텍스트 노드)
        await setNamedText(`product-option-${p.index}`, p.option);

        // 3. 원가 (숫자 치환 + 가격 부분 취소선)
        const originName = `product-origin-price-${p.index}`;
        const originNodes = findInClone(originName);
        if (originNodes.length === 0) {
            log.push(`- ${originName}: 노드 없음`);
        } else if (p.originPrice) {
            const priceFormatted = ensureWon(formatNumber(p.originPrice));
            for (const node of originNodes) {
                if (node.type !== 'TEXT') continue;
                const replaced = replaceLastNumberSequence(node.characters, priceFormatted);
                const finalText = replaced !== null && replaced !== undefined ? replaced : priceFormatted;
                try {
                    await setTextNode(node, finalText);
                    applyStrikethroughToPrice(node, priceFormatted);
                    textApplied++;
                    log.push(`✓ ${originName} → ${finalText}`);
                } catch (e) {
                    log.push(`✗ ${originName}: ${describeError(e)}`);
                }
            }
        } else {
            log.push(`- ${originName}: 원가 비어있어 스킵`);
        }

        // 4. 할인율 (숫자만 치환, "~45%" / "최대 45%" 템플릿 유지)
        const rateOnly = (p.discountRate || '').replace(/[^\d]/g, '');
        await setNamedTextNumeric(`product-discount-rate-${p.index}`, rateOnly);

        // 5. 최종 할인가
        const finalPriceFormatted = ensureWon(formatNumber(p.finalPrice));
        await setNamedTextNumeric(`product-final-price-${p.index}`, finalPriceFormatted);

        // 6. 이미지
        if (!p.imageUrl) {
            log.push(`- product-image-${p.index}: URL 없어 스킵`);
            continue;
        }
        const imgNodeName = `product-image-${p.index}`;
        const imgNodes = findInClone(imgNodeName);
        if (imgNodes.length === 0) {
            log.push(`- ${imgNodeName}: 노드 없음`);
            continue;
        }
        const url = normalizeImageUrl(p.imageUrl);
        reportProgress(`이미지 로드 중: 작품 ${p.index}`);
        const { image: img, error: imgError } = await loadImageFromUrl(url);
        if (!img) {
            log.push(`✗ ${imgNodeName}: 이미지 로드 실패 (${url}) — ${imgError || '알 수 없음'}`);
            continue;
        }
        for (const n of imgNodes) {
            const target = resolveImageTarget(n);
            if (!target) {
                log.push(`✗ ${imgNodeName}: 이미지 넣을 레이어 못 찾음`);
                continue;
            }
            if (applyImageToNode(target, img.hash)) {
                imageApplied++;
                log.push(`✓ ${imgNodeName} → ${target.name}`);
            }
        }
    }

    // ───── d+ 혜택가 뱃지 visible 토글 ─────
    // 02-product-0N 컨테이너 안의 membership_badge를 작품별로 on/off
    for (const p of products) {
        const padded = String(p.index).padStart(2, '0');
        const containerName = `02-product-${padded}`;
        const containers = root.findAll((n) => n.name === containerName);
        if (containers.length === 0) {
            log.push(`- ${containerName}: 컨테이너 없음 (뱃지 스킵)`);
            continue;
        }
        for (const container of containers) {
            if (!('findAll' in container)) continue;
            const badges = container.findAll((n) => n.name === 'membership_badge');
            if (badges.length === 0) {
                log.push(`- ${containerName} > membership_badge: 뱃지 노드 없음`);
                continue;
            }
            for (const badge of badges) {
                badge.visible = p.useBadge !== false;
                log.push(`✓ ${containerName} > membership_badge: ${badge.visible ? '표시' : '숨김'}`);
            }
        }
    }

    // ───── 이벤트 날짜 → deposit-notice / coupon-notice의 M/D(요일) 패턴 치환 ─────
    const eventDateFormatted = formatEventDate(eventDateIso);
    if (eventDateFormatted) {
        for (const noticeName of ['deposit-notice', 'coupon-notice']) {
            const nodes = findInClone(noticeName);
            if (nodes.length === 0) {
                log.push(`- ${noticeName}: 노드 없음`);
                continue;
            }
            for (const node of nodes) {
                if (node.type !== 'TEXT') continue;
                const replaced = replaceEventDatePatterns(node.characters, eventDateFormatted);
                if (!replaced) {
                    log.push(`✗ ${noticeName}: "M/D(요일)" 패턴 못 찾음 (템플릿 텍스트 확인 필요)`);
                    continue;
                }
                try {
                    await setTextNode(node, replaced);
                    textApplied++;
                    log.push(`✓ ${noticeName} → 날짜 ${eventDateFormatted}로 치환`);
                } catch (e) {
                    log.push(`✗ ${noticeName}: ${describeError(e)}`);
                }
            }
        }
    } else if (eventDateIso) {
        log.push(`✗ 이벤트 날짜 포맷 오류: ${eventDateIso}`);
    } else {
        log.push('- 이벤트 날짜 입력 없음 (적립금/쿠폰 안내 스킵)');
    }

    return { textApplied, imageApplied };
}

// 선택된 노드들이 속한 페이지 직속 컨테이너(프레임/섹션)를 반환 — 중복 제거
function resolveSearchRoots() {
    const selection = figma.currentPage.selection;
    if (selection.length === 0) return [];
    const seen = new Set();
    const out = [];
    for (const sel of selection) {
        let cur = sel;
        while (cur && cur.parent && cur.parent.type !== 'PAGE') {
            cur = cur.parent;
        }
        if (cur && !seen.has(cur.id)) {
            seen.add(cur.id);
            out.push(cur);
        }
    }
    return out;
}

// ───── 새 섹션 생성 (템플릿 복제 후 주입) ─────
async function runGenerateSection(productCount, eventDateIso, products) {
    if (productCount !== 5 && productCount !== 6) {
        reportError('작품 수는 5 또는 6이어야 합니다.');
        return;
    }
    reportProgress('템플릿 섹션 찾는 중...');
    const template = await findTemplateFrame(productCount);
    if (!template) {
        reportError(
            `"${TEMPLATE_SECTION_NAME}" 섹션 안에서 이름이 "템플릿(${productCount})"인 섹션/프레임을 찾지 못했습니다.\n` +
            `Figma에서 "${TEMPLATE_SECTION_NAME}" 섹션 안의 "템플릿(${productCount})" 이름이 정확한지 확인해주세요.`
        );
        return;
    }
    reportProgress('템플릿 복제 중...');
    const clone = template.clone();
    const viewport = figma.viewport.center;
    clone.x = viewport.x - clone.width / 2;
    clone.y = viewport.y - clone.height / 2;
    clone.name = `${template.name} (${new Date().toLocaleDateString('ko-KR')})`;
    figma.currentPage.appendChild(clone);

    const log = [];
    const result = await applyProductsToRoot(clone, products, eventDateIso, log);

    figma.currentPage.selection = [clone];
    figma.viewport.scrollAndZoomIntoView([clone]);
    figma.notify(`✓ 섹션 생성 완료 · 텍스트 ${result.textApplied}개 / 이미지 ${result.imageApplied}개`);
    figma.ui.postMessage({
        type: 'done',
        textApplied: result.textApplied,
        imageApplied: result.imageApplied,
        log,
    });
}

// ───── 내용만 다시 적용 (선택된 프레임/섹션에 덮어쓰기) ─────
async function runUpdateContent(eventDateIso, products) {
    const roots = resolveSearchRoots();
    if (roots.length === 0) {
        reportError('업데이트할 섹션/프레임의 아무 노드를 Figma에서 먼저 선택해주세요.');
        return;
    }
    reportProgress(`내용 덮어쓰는 중... (대상: ${roots.map((r) => r.name).join(', ')})`);

    const log = [];
    let textApplied = 0;
    let imageApplied = 0;
    for (const root of roots) {
        log.push(`[${root.name}]`);
        const result = await applyProductsToRoot(root, products, eventDateIso, log);
        textApplied += result.textApplied;
        imageApplied += result.imageApplied;
    }
    figma.notify(`✓ 내용 업데이트 완료 · 텍스트 ${textApplied}개 / 이미지 ${imageApplied}개`);
    figma.ui.postMessage({ type: 'done', textApplied, imageApplied, log });
}

// ───────── 상태 저장/복원 ─────────

async function loadState() {
    try {
        const stored = await figma.clientStorage.getAsync(STATE_KEY);
        figma.ui.postMessage({
            type: 'restore-state',
            state: stored || null,
        });
    } catch (e) {
        console.error('state load failed:', e);
    }
}
setTimeout(() => { void loadState(); }, 50);

// ───────── 메시지 핸들러 ─────────

figma.ui.onmessage = async (raw) => {
    const msg = (raw && raw.pluginMessage) ? raw.pluginMessage : raw;
    if (!msg) return;

    if (msg.type === 'save-state') {
        try { await figma.clientStorage.setAsync(STATE_KEY, msg.state || {}); } catch (e) { console.error(e); }
        return;
    }
    if (msg.type === 'clear-state') {
        try { await figma.clientStorage.deleteAsync(STATE_KEY); } catch (e) { console.error(e); }
        return;
    }
    if (msg.type === 'cancel') {
        figma.closePlugin();
        return;
    }

    try {
        if (msg.type === 'generate-section') {
            const productCount = parseInt(msg.productCount, 10);
            const eventDateIso = String(msg.eventDate || '');
            const products = Array.isArray(msg.products) ? msg.products : [];
            await runGenerateSection(productCount, eventDateIso, products);
        } else if (msg.type === 'update-content') {
            const eventDateIso = String(msg.eventDate || '');
            const products = Array.isArray(msg.products) ? msg.products : [];
            await runUpdateContent(eventDateIso, products);
        }
    } catch (e) {
        reportError('실행 오류: ' + describeError(e));
    }
};
