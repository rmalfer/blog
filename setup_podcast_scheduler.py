#!/usr/bin/env python3
"""
Configurador do Windows Task Scheduler para o Podcast & Audiobooks (Um Futuro Próximo).

Cria a tarefa agendada `FuturoProximoPodcast` executada automaticamente a cada 3 dias às 10:30:
- Gera novo episódio Radar (3 notícias inéditas) na voz clonada 'Minha Voz' + upload no Cloudflare R2;
- Narra até 2 artigos publicados pendentes para ativar o player 'Ouvir esta Matéria'.

Uso:
  python setup_podcast_scheduler.py create --time 10:30 --days 3
  python setup_podcast_scheduler.py check
  python setup_podcast_scheduler.py remove
"""

import argparse
import subprocess
import sys
from pathlib import Path


def create_podcast_task(task_name: str = 'FuturoProximoPodcast', time_str: str = '10:30', every_days: int = 3):
    project_dir = Path(__file__).resolve().parent
    bat_file = project_dir / 'run_podcast_auto.bat'
    command = f'cmd.exe /c "{bat_file}"'

    print("📋 Configurando tarefa agendada do Podcast no Windows Task Scheduler")
    print(f"   Nome da tarefa:  {task_name}")
    print(f"   Frequência:      A cada {every_days} dias às {time_str}")
    print(f"   Comando:         {command}\n")

    subprocess.run(['schtasks', '/delete', '/tn', task_name, '/f'], capture_output=True, text=True)

    # Tenta criar com /rl HIGHEST; se sem privilégio Admin, cria no contexto do usuário atual (não exige elevação)
    cmd_highest = [
        'schtasks', '/create',
        '/tn', task_name,
        '/tr', command,
        '/sc', 'daily',
        '/mo', str(every_days),
        '/st', time_str,
        '/rl', 'HIGHEST',
        '/f',
    ]
    res = subprocess.run(cmd_highest, capture_output=True, text=True)
    if res.returncode != 0:
        cmd_user = [
            'schtasks', '/create',
            '/tn', task_name,
            '/tr', command,
            '/sc', 'daily',
            '/mo', str(every_days),
            '/st', time_str,
            '/f',
        ]
        res = subprocess.run(cmd_user, capture_output=True, text=True)

    if res.returncode == 0:
        print(f"✅ Tarefa '{task_name}' criada com sucesso! (A cada {every_days} dias às {time_str})")
        print(f'   Verificar: schtasks /query /tn "{task_name}"')
        print(f'   Executar agora: schtasks /run /tn "{task_name}"')
        print(f'   Remover:   schtasks /delete /tn "{task_name}" /f')
        return 0
    else:
        print(f"❌ Erro ao criar tarefa:\n{res.stderr or res.stdout}")
        return 1


def check_podcast_task(task_name: str = 'FuturoProximoPodcast'):
    res = subprocess.run(['schtasks', '/query', '/tn', task_name, '/v', '/fo', 'list'], capture_output=True, text=True)
    if res.returncode == 0:
        print(res.stdout)
        return 0
    print(f"❌ Tarefa '{task_name}' não encontrada.")
    return 1


def remove_podcast_task(task_name: str = 'FuturoProximoPodcast'):
    res = subprocess.run(['schtasks', '/delete', '/tn', task_name, '/f'], capture_output=True, text=True)
    if res.returncode == 0:
        print(f"✅ Tarefa '{task_name}' removida com sucesso!")
        return 0
    print(f"❌ Erro ao remover tarefa: {res.stderr or res.stdout}")
    return 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Agendamento automático do Podcast & Audiobooks (Um Futuro Próximo)')
    parser.add_argument('action', choices=['create', 'check', 'remove'], default='create', nargs='?')
    parser.add_argument('--time', default='10:30')
    parser.add_argument('--days', type=int, default=3)
    parser.add_argument('--name', default='FuturoProximoPodcast')
    args = parser.parse_args()

    if args.action == 'create':
        sys.exit(create_podcast_task(args.name, args.time, args.days))
    elif args.action == 'check':
        sys.exit(check_podcast_task(args.name))
    else:
        sys.exit(remove_podcast_task(args.name))
