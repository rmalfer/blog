#!/usr/bin/env python3
"""
CLI Nativo do X.com via Google Chrome (Zero Tokens / Zero API / Anti-Robô).

Fluxos disponíveis:
  python main_x_chrome.py login
      Abre o Google Chrome real com perfil persistente local para fazer login no x.com.

  python main_x_chrome.py audit
      Acessa @umfuturoproximo no Chrome, cruza com todas as matérias publicadas no portal
      (Supabase) e mostra exatamente o que já foi postado e o que ainda falta subir.

  python main_x_chrome.py audit --offline
      Avalia apenas Supabase vs histórico/fila local sem abrir o Chrome.

  python main_x_chrome.py publish
      Audita o perfil, prepara um lote orgânico de 3 artigos com textos variados (Ollama/humanizado),
      exibe prévia para aprovação e sobe de 3 em 3 com cadência humana e intervalos aleatórios.

  python main_x_chrome.py publish --batch 3 --min-delay 240 --max-delay 480 --media auto --link-mode inline
  python main_x_chrome.py publish --dry-run --offline
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from src.pipeline_supabase import load_settings, setup_logging
from src.social.x_chrome_automation import (
    CHROME_PROFILE_DIR,
    X_AUDIT_REPORT_PATH,
    ensure_logged_in,
    evaluate_x_status,
    publish_batch_to_x,
)
from src.social.x_chrome_cdp import DEFAULT_DEBUG_PORT, NativeChromeCDP


def _print_audit_report(report: dict) -> None:
    print("\n" + "=" * 74)
    print(f"📊 AUDITORIA X.COM ({report['x_handle']}) vs PORTAL UM FUTURO PRÓXIMO")
    print("=" * 74)
    print(f"  • Artigos publicados no blog (Supabase): {report['total_blog_articles']}")
    if report['scraped_profile_posts'] > 0:
        print(f"  • Posts conferidos no topo do X:         {report['scraped_profile_posts']}")
    else:
        print("  • Fonte da avaliação:                    Banco (Supabase) + histórico local (instantâneo)")
    print(f"  • Artigos JÁ publicados no X:            {report['published_on_x_count']}")
    if report.get('published_muse_on_x_count', 0) > 0:
        print(f"  • Vídeos Insta/Muse JÁ no X:             {report['published_muse_on_x_count']}")
    print(f"  • Artigos PENDENTES para subir no X:     {report['pending_articles_count']}")
    if report['pending_muse_count'] > 0:
        print(f"  • Vídeos Insta/Muse PENDENTES no X:      {report['pending_muse_count']} (incluídos automaticamente na fila)")

    synced = report.get('newly_synced_from_profile') or []
    if synced:
        print(f"\n🔄 {len(synced)} post(s) encontrado(s) no seu perfil do X e sincronizado(s) automaticamente:")
        for it in synced:
            print(f"   ✅ {it['title'][:64]} -> {it.get('x_url', '')}")

    pub_articles = [p for p in (report.get('published_items') or []) if p.get('kind') == 'article']
    if pub_articles:
        print(f"\n✅ JÁ NO X ({len(pub_articles)} artigo(s)):")
        for idx, it in enumerate(pub_articles[:12], start=1):
            url_txt = f" -> {it['x_url']}" if it.get('x_url') else ''
            print(f"   {idx:2d}. [{it.get('source', '')}] {it['title'][:58]}{url_txt}")
        if len(pub_articles) > 12:
            print(f"   ... e mais {len(pub_articles) - 12} artigo(s) (veja {X_AUDIT_REPORT_PATH}).")

    pending = report.get('pending_articles') or []
    pending_muse = report.get('pending_muse') or []
    if pending:
        print(f"\n🕒 FALTAM SUBIR NO X — ARTIGOS DO BLOG ({len(pending)}):")
        for idx, it in enumerate(pending, start=1):
            dt = (it.get('published_at') or '')[:10]
            badges = []
            if it.get('has_video'):
                badges.append('MP4')
            if it.get('has_cover'):
                badges.append('Capa')
            elif it.get('image_url'):
                badges.append('FotoBlog')
            badge_str = '/'.join(badges) if badges else 'LinkCard'
            print(f"   {idx:2d}. [{dt}] ({badge_str:<8}) {it['title'][:62]}")
            print(f"       slug: {it['slug']}")

    if pending_muse:
        print(f"\n🎬 FALTAM SUBIR NO X — VÍDEOS DO INSTAGRAM / MUSE ({len(pending_muse)}):")
        for idx, it in enumerate(pending_muse, start=1):
            dt = (it.get('published_at') or '')[:10]
            badge = 'MP4' if it.get('has_video') else 'Texto'
            print(f"   {idx:2d}. [{dt}] ({badge:<8}) {it['title'][:62]}")
            print(f"       slug: {it['slug']}")

    if not pending and not pending_muse:
        print("\n🎉 Nenhum item pendente! Seu X.com está 100% em dia com o blog e o Instagram.")

    print(f"\n💾 Relatório completo salvo em: {X_AUDIT_REPORT_PATH}")
    print("=" * 74 + "\n")


def cmd_login(args) -> int:
    settings = load_settings(args.config)
    setup_logging(settings)
    x_handle = (settings.get('social') or {}).get('x_handle', '@umfuturoproximo').lstrip('@')
    profile_dir = Path(args.profile_dir) if args.profile_dir else CHROME_PROFILE_DIR

    cdp = NativeChromeCDP(profile_dir=profile_dir, port=args.port)
    try:
        cdp.launch_or_attach(start_url='https://x.com/home')
        state = ensure_logged_in(cdp, expected_handle=x_handle, max_wait_seconds=600)
        print(f"✅ Tudo pronto! Perfil salvo em: {profile_dir}")
        print(f"   Conta ativa: @{state.get('logged_handle') or x_handle}")
        print("   Você pode deixar o Chrome aberto ou fechá-lo; o login permanecerá salvo.")
        return 0
    finally:
        cdp.close_connection(close_browser=False)


def cmd_audit(args) -> int:
    settings = load_settings(args.config)
    setup_logging(settings)
    x_handle = (settings.get('social') or {}).get('x_handle', '@umfuturoproximo').lstrip('@')
    profile_dir = Path(args.profile_dir) if args.profile_dir else CHROME_PROFILE_DIR

    cdp = None
    try:
        if not args.offline:
            cdp = NativeChromeCDP(profile_dir=profile_dir, port=args.port)
            cdp.launch_or_attach(start_url='https://x.com/home')
            ensure_logged_in(cdp, expected_handle=x_handle)

        report = evaluate_x_status(
            settings_path=args.config,
            cdp=cdp,
            max_scrolls=args.scrolls,
            include_muse=not args.only_articles,
            sync_found_to_history=not args.no_sync,
            sync_to_supabase=args.sync_supabase,
            order=args.order,
            full_scan=getattr(args, 'full_scan', False),
        )
        _print_audit_report(report)
        return 0
    finally:
        if cdp is not None:
            cdp.close_connection(close_browser=False)


def cmd_publish(args) -> int:
    settings = load_settings(args.config)
    setup_logging(settings)
    profile_dir = Path(args.profile_dir) if args.profile_dir else CHROME_PROFILE_DIR
    only_slugs = [s.strip() for s in args.slugs.split(',') if s.strip()] if args.slugs else None

    res = publish_batch_to_x(
        settings_path=args.config,
        batch_size=args.batch,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
        media_mode=args.media,
        link_mode=args.link_mode,
        order=args.order,
        include_muse=not args.only_articles,
        use_ai=not args.no_ai,
        dry_run=args.dry_run,
        auto_confirm=args.yes,
        skip_scrape=(not getattr(args, 'sync_x', False)) or args.offline,
        max_scrolls=args.scrolls,
        port=args.port,
        profile_dir=profile_dir,
        only_slugs=only_slugs,
    )
    errors = sum(1 for r in (res.get('results') or []) if isinstance(r, dict) and r.get('status') == 'error')
    return 0 if errors == 0 else 1


def _interactive_menu() -> int:
    print("\n" + "=" * 66)
    print("🐦 UM FUTURO PRÓXIMO — ASSISTENTE NATIVO X.COM (VIA CHROME)")
    print("   Sem tokens • Sem API • Lotes de 3 em 3 • Cadência Humana")
    print("=" * 66)
    print("  [1] Abrir Chrome e fazer Login no X.com (salva sessão local)")
    print("  [2] Avaliar rápido pelo Banco (Supabase + histórico, instantâneo)")
    print("  [3] Publicar lote de 3 (consulta o banco e sobe direto no Chrome)")
    print("  [4] Sincronizar topo do perfil no X (detecta posts manuais recentes)")
    print("  [5] Simular lote de 3 (Dry-Run sem postar)")
    print("  [0] Sair")
    print("=" * 66)
    choice = input("Escolha uma opção [1-5 / 0]: ").strip()

    ns_base = dict(
        config=None,
        port=DEFAULT_DEBUG_PORT,
        profile_dir=None,
        scrolls=28,
        only_articles=False,
        order='newest',
    )
    if choice == '1':
        return cmd_login(argparse.Namespace(**ns_base))
    if choice == '2':
        return cmd_audit(argparse.Namespace(**ns_base, offline=True, no_sync=False, sync_supabase=False, full_scan=False))
    if choice == '3':
        return cmd_publish(argparse.Namespace(
            **ns_base,
            batch=3,
            min_delay=180,
            max_delay=420,
            media='auto',
            link_mode='inline',
            no_ai=False,
            dry_run=False,
            yes=False,
            offline=False,
            sync_x=False,
            slugs='',
        ))
    if choice == '4':
        return cmd_audit(argparse.Namespace(**ns_base, offline=False, no_sync=False, sync_supabase=True, full_scan=False))
    if choice == '5':
        return cmd_publish(argparse.Namespace(
            **ns_base,
            batch=3,
            min_delay=180,
            max_delay=420,
            media='auto',
            link_mode='inline',
            no_ai=False,
            dry_run=True,
            yes=False,
            offline=True,
            sync_x=False,
            slugs='',
        ))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Auditoria e Publicação Orgânica no X.com via Google Chrome Nativo (sem tokens)'
    )
    sub = parser.add_subparsers(dest='command')

    def add_common(p):
        p.add_argument('--config', default=None, help='Caminho opcional para config/settings.yaml')
        p.add_argument('--port', type=int, default=DEFAULT_DEBUG_PORT, help='Porta CDP local do Chrome (padrão: 9222)')
        p.add_argument('--profile-dir', default=None, help='Pasta do perfil persistente do Chrome')

    # login
    p_login = sub.add_parser('login', help='Abre o Google Chrome real para login manual no x.com')
    add_common(p_login)
    p_login.set_defaults(func=cmd_login)

    # audit
    p_audit = sub.add_parser('audit', help='Avalia o que já foi publicado no X vs o que falta no blog')
    add_common(p_audit)
    p_audit.add_argument('--offline', action='store_true', help='Usa apenas Banco (Supabase) + histórico local sem abrir o Chrome')
    p_audit.add_argument('--full-scan', action='store_true', help='Força varredura completa do perfil no X (por padrão para assim que alcança posts já no banco)')
    p_audit.add_argument('--scrolls', type=int, default=28, help='Limite máximo de rolagens no perfil do X (padrão: 28)')
    p_audit.add_argument('--only-articles', action='store_true', help='Ignorar vídeos externos do Instagram (Muse) e listar só artigos do blog')
    p_audit.add_argument('--order', choices=['newest', 'oldest'], default='newest', help='Ordenação dos pendentes')
    p_audit.add_argument('--no-sync', action='store_true', help='Não atualizar social_history.json com posts encontrados')
    p_audit.add_argument('--sync-supabase', action='store_true', help='Também gravar os links encontrados no Supabase')
    p_audit.set_defaults(func=cmd_audit)

    # publish
    p_pub = sub.add_parser('publish', help='Sobe lote orgânico (padrão 3 em 3) no X.com via Chrome')
    add_common(p_pub)
    p_pub.add_argument('--batch', type=int, default=3, help='Quantidade de artigos por execução (padrão: 3)')
    p_pub.add_argument('--min-delay', type=int, default=180, help='Pausa mínima em segundos entre posts (padrão: 180s = 3min)')
    p_pub.add_argument('--max-delay', type=int, default=420, help='Pausa máxima em segundos entre posts (padrão: 420s = 7min)')
    p_pub.add_argument(
        '--media',
        choices=['auto', 'image', 'video', 'card'],
        default='auto',
        help='Mídia: auto (alterna foto editorial e link card), image, video (MP4) ou card (apenas card do link)',
    )
    p_pub.add_argument(
        '--link-mode',
        choices=['inline', 'reply'],
        default='inline',
        help='Link no post principal (inline) ou na 1ª resposta (reply)',
    )
    p_pub.add_argument('--order', choices=['newest', 'oldest'], default='newest', help='Ordem: newest (mais recentes) ou oldest (mais antigos)')
    p_pub.add_argument('--only-articles', action='store_true', help='Publicar apenas artigos do blog (ignorar vídeos do Instagram/Muse)')
    p_pub.add_argument('--slugs', default='', help='Lista opcional de slugs específicos separados por vírgula')
    p_pub.add_argument('--scrolls', type=int, default=28, help='Limite de rolagens caso --sync-x seja usado (padrão: 28)')
    p_pub.add_argument('--sync-x', action='store_true', help='Faz checagem incremental rápida no topo do X antes de postar (por padrão consulta apenas o banco/histórico)')
    p_pub.add_argument('--offline', action='store_true', help='Modo offline (usado junto com --dry-run)')
    p_pub.add_argument('--no-ai', action='store_true', help='Não usar Ollama local; usa apenas variação determinística')
    p_pub.add_argument('--dry-run', action='store_true', help='Apenas simula e exibe os 3 textos sem publicar')
    p_pub.add_argument('--yes', '-y', action='store_true', help='Não pede confirmação interativa antes de publicar')
    p_pub.set_defaults(func=cmd_publish)

    return parser


def main() -> int:
    parser = build_parser()
    if len(sys.argv) == 1:
        return _interactive_menu()
    args = parser.parse_args()
    if not getattr(args, 'command', None):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n⏹️  Execução interrompida pelo usuário. Todos os posts já enviados foram salvos no histórico.")
        sys.exit(130)
