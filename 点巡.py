import argparse
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QApplication
from loguru import logger

from Event import ScriptEvent
from Plugin.Manager import PluginManager
import Recorder
import UIFunc
from Util.RunScriptClass import RunScriptCMDClass, StopFlag


def to_abs_path(*args):
    root = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(__file__)
    return os.path.join(root, *args)


def main():
    if getattr(sys, 'frozen', False):
        local_app_data = os.environ.get('LOCALAPPDATA', str(Path.home()))
        data_dir = Path(local_app_data) / '点巡'
        data_dir.mkdir(parents=True, exist_ok=True)
        log_dir = data_dir / 'logs'
        log_dir.mkdir(exist_ok=True)
        logging.basicConfig(filename=log_dir / 'startup.log', level=logging.INFO,
                            format='%(asctime)s %(levelname)s %(message)s')
        try:
            return _main(data_dir)
        except Exception:
            logging.exception('Application startup failed')
            import traceback
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(None, '点巡 启动失败',
                                 f'详细错误已保存到 {log_dir / "startup.log"}\n\n{traceback.format_exc()[-3000:]}')
            return 1
    return _main()


def _main(data_dir=None):
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    ui = UIFunc.UIFunc(app, data_dir=data_dir)

    ui.show()
    return app.exec()


@logger.catch
def single_run(script_path, run_times):
    flag = StopFlag(False)
    thread = RunScriptCMDClass(script_path, run_times, flag)

    stop_name = 'f9'

    @Slot(ScriptEvent)
    def on_keyboard_event(event):
        key_name = event.action[1].lower()
        if key_name == stop_name:
            logger.debug('break exit!')
            flag.value = True
            thread.stop()
        return True

    Recorder.setuphook(commandline=True)
    Recorder.set_callback(on_keyboard_event)

    PluginManager.reload()
    eventloop = QApplication(sys.argv)

    thread.finished.connect(lambda: eventloop.exit(1 if thread.outcome == 'failed' else 0))
    thread.start()

    try:
        exit_code = eventloop.exec()
    finally:
        Recorder.dispose()
    sys.exit(exit_code)


if __name__ == '__main__':
    logger.debug(sys.argv)
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser()
        parser.add_argument('scripts',
                            help='Path for the scripts',
                            type=str,
                            nargs='+'
                            )
        parser.add_argument('-rt', '--runtimes',
                            help='Run times for the script',
                            type=int,
                            default=1
                            )
        args = vars(parser.parse_args())
        logger.debug(args)
        try:
            single_run(args['scripts'], run_times=args['runtimes'])
        except Exception:
            logging.basicConfig(level=logging.ERROR)
            logging.exception('Command-line script failed')
            sys.exit(1)
    else:
        sys.exit(main())
