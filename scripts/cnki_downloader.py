#!/usr/bin/env python3
"""
CNKI论文批量下载工具
CNKI Academic Paper Batch Download Tool

使用方法:
  1. 手动登录知网一次，导出Cookie（见 docs/setup-guide.md）
  2. 设置环境变量或修改下方配置
  3. 运行: python3 cnki_downloader.py --keyword "算电协同"

环境变量:
  CNKI_COOKIES   Cookie字符串（从浏览器导出）
  CNKI_PROXY     CDP Proxy地址（默认 http://127.0.0.1:3456）
  SAVE_DIR       PDF保存目录（默认 ./downloads）
"""

import subprocess
import json
import time
import os
import re
import argparse
from urllib.parse import quote

# ========== 配置（可改用环境变量）==========
CNKI_PROXY = os.environ.get("CNKI_PROXY", "http://127.0.0.1:3456")
SAVE_DIR    = os.environ.get("SAVE_DIR", "./downloads")
# ==========================================

TAB_ID = ""  # 运行时自动获取


def cdp_eval(js: str, tab: str = "", timeout: int = 15) -> str:
    """通过CDP Proxy执行JS，返回结果字符串"""
    if not tab:
        tab = TAB_ID
    r = subprocess.run(
        ["curl", "-G", f"{CNKI_PROXY}/eval",
         "--data-urlencode", f"target={tab}",
         "--data-urlencode", f"script={js}",
         "-s", "--max-time", str(timeout)],
        capture_output=True, text=True, timeout=timeout + 5
    )
    try:
        return json.loads(r.stdout).get("value", "")
    except Exception:
        return ""


def navigate(url: str, tab: str = "") -> bool:
    """导航Chrome到指定URL"""
    if not tab:
        tab = TAB_ID
    encoded = quote(url, safe="")
    r = subprocess.run(
        ["curl", "-s", f"{CNKI_PROXY}/navigate?target={tab}&url={encoded}"],
        capture_output=True, timeout=15
    )
    try:
        return json.loads(r.stdout.decode()).get("ok", False)
    except Exception:
        return False


def get_targets() -> list:
    """获取所有Chrome标签页"""
    r = subprocess.run(
        ["curl", "-s", f"{CNKI_PROXY}/targets"],
        capture_output=True, text=True, timeout=10
    )
    try:
        return json.loads(r.stdout)
    except Exception:
        return []


def get_logged_in_tab() -> str:
    """找到已登录CNKI的标签页"""
    targets = get_targets()
    for t in targets:
        if "cnki" in t.get("url", "").lower() or "中国知网" in t.get("title", ""):
            return t.get("targetId", "")
    return ""


def get_search_results(tab: str = "") -> list:
    """从搜索结果页提取所有论文URL（自动降级：DOM→innerText）"""
    if not tab:
        tab = TAB_ID

    # 优先：新版动态页面的详情链接解析（可拿到 URL，支持下载）
    papers = _get_results_by_links(tab)
    if papers:
        print(f"  ✅ 链接解析法成功: {len(papers)} 篇")
        return papers

    # 降级：innerText 解析（兼容新版动态页面，但拿不到 URL）
    papers = _get_results_by_text(tab)
    if papers:
        print(f"  ✅ innerText解析法成功: {len(papers)} 篇")
        return papers

    # 降级：尝试 DOM 表格解析（旧版备用）
    papers_dom = _get_results_by_dom(tab)
    if papers_dom:
        print(f"  ✅ DOM解析法成功: {len(papers_dom)} 篇")
        return papers_dom

    print(f"  ⚠️  两解析法均失败，等待更久后重试...")
    time.sleep(5)
    papers = _get_results_by_text(tab)
    if papers:
        return papers
    return []


def _get_results_by_links(tab: str) -> list:
    """从新版动态页面直接提取详情链接与元数据（推荐路径）"""
    js = r"""(function(){
  var seen = {}, papers = [];
  var as = Array.from(document.querySelectorAll(
    'a[href*="kcms2/article/abstract"],a[href*="kcms2/detail/detail"],a[href*="kcms/detail/detail"]'
  ));
  for(var i = 0; i < as.length; i++){
    var a = as[i];
    var title = (a.innerText || '').trim();
    if(title.length < 8) continue;   // 跳过序号等短链接
    var href = a.href || '';
    if(!href || seen[href]) continue;
    seen[href] = true;
    var box = a.closest('li,tr,div') || a.parentElement;
    var text = (box ? box.innerText : '').replace(/\s+/g, ' ');
    var after = text.slice(text.indexOf(title) + title.length).trim();
    var toks = after.split(' ').filter(function(t){ return t.length > 0; });
    var di = -1;
    for(var k = 0; k < toks.length; k++){
      if(/^20\d{2}[-/]?\d{0,2}[-/]?\d{0,2}/.test(toks[k])){ di = k; break; }
    }
    var date = di >= 0 ? toks[di] : '';
    var dbtype = di >= 0 && toks[di + 1] ? toks[di + 1] : '';
    var source = di >= 1 ? toks[di - 1] : '';
    var author = di >= 2 ? toks[di - 2] : '';
    papers.push({title: title, url: href, author: author, source: source, year: date, dbtype: dbtype});
  }
  return JSON.stringify(papers.slice(0, 30));
})()"""
    result = cdp_eval(js, tab, timeout=25)
    try:
        data = json.loads(result)
        if isinstance(data, list) and len(data) > 0:
            return data
    except Exception:
        pass
    return []


def _get_results_by_text(tab: str) -> list:
    """通过 innerText 提取（兼容新版动态页面）"""
    js = r"""(function(){
  var text = (document.body ? document.body.innerText : '') || '';
  var resultsIdx = text.indexOf('共找到');
  if(resultsIdx < 0) return JSON.stringify({error: 'no results marker'});
  var section = text.slice(resultsIdx, resultsIdx + 8000);
  var lines = section.split('\n').map(function(l){ return l.trim(); }).filter(function(l){ return l.length > 0; });
  var papers = [];
  var i = 0;
  while(i < lines.length) {
    var line = lines[i];
    if(line.length > 10 && line.length < 200 && i + 2 < lines.length) {
      if(!line.match(/^\d+$/) && !line.match(/@/) && line.length > 15 &&
         !line.match(/上一页|下一页|首页|尾页|共找到|条结果/) &&
         line.length < 150) {
        var author = ''; var source = ''; var year = '';
        for(var j = i+1; j < Math.min(i+6, lines.length); j++) {
          var ctx = lines[j] || '';
          var ym = ctx.match(/(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}[-/]\d{1,2}|\d{4}年)/);
          if(ym && !year) year = ym[0];
          if((ctx.includes('学报') || ctx.includes('研究') || ctx.includes('评论') ||
              ctx.includes('民族') || ctx.includes('人民') || ctx.includes('中国') ||
              ctx.includes('学院') || ctx.includes('宗教') || ctx.includes('教育') ||
              ctx.includes('论坛') || ctx.includes('日报') || ctx.includes('期刊')) &&
             ctx.length < 40 && !ctx.match(/^\d+$/) && ctx.length > 4) {
            if(!source) source = ctx;
          }
          if(ctx.length > 0 && ctx.length < 15 && ctx.match(/^[\u4e00-\u9fa5]{2,6}$/) &&
             !ctx.includes('年') && !ctx.includes('月')) {
            if(!author) author = ctx;
          }
        }
        papers.push({title: line, url: '', author: author, source: source, year: year, dbtype: ''});
        i += 2; continue;
      }
    }
    i++;
  }
  var seen = {}; papers = papers.filter(function(p){ if(seen[p.title]) return false; seen[p.title] = true; return p.title.length > 15; });
  return JSON.stringify(papers.slice(0, 30));
})()"""
    result = cdp_eval(js, tab, timeout=25)
    try:
        data = json.loads(result)
        if isinstance(data, dict) and "error" in data:
            return []
        if isinstance(data, list) and len(data) > 0:
            return data
    except Exception:
        pass
    return []


def _get_results_by_dom(tab: str) -> list:
    """通过 DOM 表格提取（旧版备用）"""
    js = r"""(function(){
  var t = document.querySelector('.result-table,#GridCpTable,.list-tab')
      || Array.from(document.querySelectorAll('table')).find(function(t){
        return t.querySelector('a[href*=kcms2]');
      });
  if(!t) return JSON.stringify({error: 'no table'});
  var rows = t.querySelectorAll('tr');
  var r = [];
  for(var row of rows){
    var cells = row.querySelectorAll('td');
    if(cells.length < 5) continue;
    var link = row.querySelector('a[href*=kcms2]');
    if(!link) continue;
    r.push({
      seq:    cells[0].textContent.trim(),
      title:  link.textContent.trim().slice(0, 80),
      url:    link.href,
      source: cells.length > 2 ? cells[2].textContent.trim().replace(/\s+/g,'') : '',
      date:   cells.length > 3 ? cells[3].textContent.trim() : '',
      dbtype: cells.length > 4 ? cells[4].textContent.trim() : ''
    });
  }
  return JSON.stringify(r);
})()"""
    result = cdp_eval(js, tab)
    try:
        data = json.loads(result)
        if isinstance(data, dict) and "error" in data:
            return []
        if isinstance(data, list) and len(data) > 0:
            return data
    except Exception:
        pass
    return []


def extract_pdf_url(detail_url: str, tab: str = "") -> str:
    """
    访问论文详情页，提取PDF下载URL
    返回: PDF URL 或 None（无PDF/触发安全验证）
    """
    if not tab:
        tab = TAB_ID

    # 导航到详情页
    ok = navigate(detail_url, tab)
    if not ok:
        return None
    time.sleep(6)

    # 检测安全验证
    title = cdp_eval("document.title", tab)
    if "安全验证" in title or "verify" in title.lower():
        print(f"    ⚠️ 安全验证拦截")
        return None

    # 优先走页面上的"PDF下载"按钮（由浏览器带登录态与来源信息发起）
    js_pdfbtn = r"""(function(){
  var a = document.getElementById('pdfDown');
  if(!a) a = Array.from(document.querySelectorAll('a')).find(function(x){
    return (x.innerText || '').replace(/\s+/g,'') === 'PDF下载';
  });
  return a && a.href ? a.href : '';
})()"""
    btn_url = cdp_eval(js_pdfbtn, tab)
    if btn_url and btn_url.startswith("http"):
        go = "window.location.href='" + btn_url.replace("'", "\\'") + "'; 'nav'"
        cdp_eval(go, tab)
        time.sleep(7)
        final_url = cdp_eval("location.href", tab) or ""
        if "htmlread" in final_url or "ErrorMsg" in final_url:
            print(f"    ⚠️ 需机构权益/付费，无法下载全文")
            return None
        if final_url.startswith("http"):
            if ".pdf" in final_url or "get/pdf" in final_url:
                return final_url
            print(f"    ⚠️ 已触发下载但无法取得直链（可能为付费文章）")
            return None

    # 兜底：页面中的 a.cnki.net 公开 PDF 链接（仅限明确为本文的链接，使用前请复核）
    js2 = r"""(function(){
  var btns = document.querySelectorAll('a[onclick*="pdf"],a[href*="a.cnki.net"]');
  for(var b of btns){
    var h = b.href || b.getAttribute('onclick') || '';
    if(h.includes('a.cnki.net') && h.includes('pdf')) return h.slice(0,150);
  }
  return null;
})()"""
    result = cdp_eval(js2, tab)
    if result and result != "null" and result.startswith("http"):
        return result
    return None


def download_pdf(pdf_url: str, save_path: str) -> bool:
    """
    用curl下载PDF（无需认证，a.cnki.net公开）
    """
    os.makedirs(os.path.dirname(save_path) or ".", exist_ok=True)
    ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    r = subprocess.run(
        ["curl", "-L", "-o", save_path, "-s", "--max-time", "30", "-A", ua, pdf_url],
        capture_output=True, timeout=35
    )
    if os.path.exists(save_path):
        size = os.path.getsize(save_path)
        if size > 5000:
            with open(save_path, "rb") as f:
                return f.read(5) == b"%PDF-"
    return False


def extract_abstract(detail_url: str, tab: str = "") -> str:
    """
    访问论文详情页，提取摘要文本（个人账号可用，无需机构权益）
    返回: 摘要文本或空字符串
    """
    if not tab:
        tab = TAB_ID
    ok = navigate(detail_url, tab)
    if not ok:
        return ""
    time.sleep(6)
    js = r"""(function(){
  var el = document.querySelector('.abstract-text, .abstractText, dd.abstract');
  if(el) return (el.innerText || '').replace(/\s+/g, ' ').slice(0, 800);
  var html = document.body ? document.body.innerHTML : '';
  var m = html.match(/摘要[\s\S]{0,40}?<[^>]+>([^<]{30,600})/);
  if(m) return m[1].replace(/\s+/g, ' ').slice(0, 800);
  return '';
})()"""
    return cdp_eval(js, tab, timeout=25) or ""


def next_page(tab: str = "") -> bool:
    """点击下一页，返回是否成功"""
    if not tab:
        tab = TAB_ID

    js = r"""(function(){
  var pages = document.querySelectorAll('.pagesnums a,.pager a');
  for(var p of pages){
    if(p.textContent.trim().includes('\u4e0b\u4e00\u9875') || p.textContent.includes('>>')){
      p.dispatchEvent(new MouseEvent('click',{bubbles:true}));
      return true;
    }
  }
  return false;
})()"""
    result = cdp_eval(js, tab)
    time.sleep(3)
    return result == "true"


# ========== 主流程 ==========

def main():
    parser = argparse.ArgumentParser(description="CNKI论文批量下载工具")
    parser.add_argument("--keyword", "-k", default=os.environ.get("KEYWORD", "算电协同"),
                        help="搜索关键词（默认: 算电协同）")
    parser.add_argument("--pages", "-p", type=int, default=1,
                        help="抓取页数（默认: 1）")
    parser.add_argument("--type", "-t", default="all",
                        choices=["all", "journal", "newspaper"],
                        help="论文类型: all/journal/newspaper（默认: all）")
    parser.add_argument("--skip-pdf", action="store_true",
                        help="仅提取URL，不下载PDF")
    parser.add_argument("--abstracts", action="store_true",
                        help="采集摘要并保存为Markdown笔记（个人账号可用，无需机构权益）")
    args = parser.parse_args()

    global TAB_ID
    TAB_ID = get_logged_in_tab()
    if not TAB_ID:
        print("❌ 找不到已登录CNKI的Chrome标签页")
        print("请先用Chrome登录 https://login.cnki.net/")
        return

    print(f"✅ 已找到CNKI标签页: {TAB_ID[:20]}...")
    print(f"搜索词: {args.keyword}")
    print(f"保存目录: {SAVE_DIR}")
    os.makedirs(SAVE_DIR, exist_ok=True)

    # 1. 导航到搜索结果
    search_url = f"https://kns.cnki.net/kns8s/defaultresult/index?kw={quote(args.keyword)}&korder=SC"
    print(f"\n--- 导航到搜索结果 ---")
    navigate(search_url, TAB_ID)
    time.sleep(6)

    all_papers = []
    for page in range(1, args.pages + 1):
        print(f"\n--- 第 {page}/{args.pages} 页 ---")
        papers = get_search_results(TAB_ID)
        if not papers:
            print("⚠️ 未提取到论文，可能需要增加等待时间")
            # 打印页面标题辅助诊断
            title = cdp_eval("document.title", TAB_ID)
            body_preview = cdp_eval("document.body.innerText.slice(0,200)", TAB_ID)
            print(f"  页面标题: {title}")
            print(f"  内容预览: {body_preview[:150]}")
            break

        # 按类型过滤
        if args.type == "journal":
            papers = [p for p in papers if "期刊" in p.get("dbtype", "")]
        elif args.type == "newspaper":
            papers = [p for p in papers if "报纸" in p.get("dbtype", "")]

        print(f"本页找到 {len(papers)} 篇论文（类型: {args.type}）")
        all_papers.extend(papers)

        if page < args.pages:
            if next_page(TAB_ID):
                time.sleep(5)
            else:
                print("已到最后一页")
                break

    print(f"\n共获取 {len(all_papers)} 篇论文")

    # 保存URL列表
    url_list_path = os.path.join(SAVE_DIR, f"urls_{int(time.time())}.json")
    with open(url_list_path, "w", encoding="utf-8") as f:
        json.dump(all_papers, f, ensure_ascii=False, indent=2)
    print(f"URL列表已保存: {url_list_path}")

    if args.abstracts:
        print(f"\n--- 开始采集摘要 ---")
        for i, paper in enumerate(all_papers, 1):
            print(f"[{i}/{len(all_papers)}] {paper['title'][:40]}")
            ab = extract_abstract(paper["url"], TAB_ID)
            paper["abstract"] = ab
            time.sleep(1)

        notes_path = os.path.join(SAVE_DIR, f"abstracts_{int(time.time())}.md")
        with open(notes_path, "w", encoding="utf-8") as f:
            f.write("# 知网文献摘要笔记\n\n")
            f.write(f"> 采集时间：{time.strftime('%Y-%m-%d %H:%M')}；个人账号模式（无机构权益，全文需另行获取）\n\n")
            for i, paper in enumerate(all_papers, 1):
                f.write(f"## {i}. {paper['title']}\n\n")
                f.write(f"- 作者：{paper.get('author', '')}\n")
                f.write(f"- 来源：{paper.get('source', '')}\n")
                f.write(f"- 日期：{paper.get('year', '')}\n")
                f.write(f"- 类型：{paper.get('dbtype', '')}\n")
                f.write(f"- 链接：{paper.get('url', '')}\n\n")
                f.write(f"**摘要：** {paper.get('abstract', '') or '（未提取到摘要）'}\n\n---\n\n")
        print(f"\n摘要笔记已保存: {notes_path}")
        return

    if args.skip_pdf:
        print("\n✅ 完成（skip-pdf模式）")
        return

    # 2. 逐篇提取PDF并下载
    print(f"\n--- 开始下载PDF ---")
    success = fail = skip = 0

    for i, paper in enumerate(all_papers, 1):
        db = paper.get("dbtype", "")
        safe_title = re.sub(r"[\\/:*?\"<>|]", "_", paper["title"])[:40]
        print(f"\n[{i}/{len(all_papers)}] {paper['title'][:45]} [{db}]")

        # 报纸通常无PDF
        if "报纸" in db:
            print(f"  ⏭ 报纸文章，无PDF，跳过")
            skip += 1
            continue

        pdf_url = extract_pdf_url(paper["url"], TAB_ID)
        if not pdf_url:
            fail += 1
            continue

        print(f"  📄 PDF: {pdf_url[:70]}...")
        save_path = os.path.join(SAVE_DIR, f"{safe_title}.pdf")
        ok = download_pdf(pdf_url, save_path)

        if ok:
            size = os.path.getsize(save_path)
            print(f"  ✅ 成功 ({size // 1024}KB) -> {os.path.basename(save_path)}")
            success += 1
        else:
            print(f"  ❌ 下载失败")
            fail += 1

        time.sleep(1.5)  # 避免请求过快

    # 3. 汇总
    print(f"\n{'='*50}")
    print(f"完成！成功 {success} | 失败 {fail} | 跳过 {skip} | 总计 {len(all_papers)}")
    print(f"保存目录: {SAVE_DIR}")


if __name__ == "__main__":
    main()
