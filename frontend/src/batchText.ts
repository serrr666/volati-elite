import {getLanguage} from './i18n';
import type {Language} from './languages';

// Keep each short label together with its translations.
const index:Record<Language,number>={en:0,ru:1,'zh-CN':2,es:3,de:4,fr:5};
const labels = {
    profiles:['Profiles','Профили','配置方案','Perfiles','Profile','Profils'],
    triage:['Quick Triage','Быстрая проверка','快速初筛','Triaje rápido','Schnelle Erstprüfung','Triage rapide'],
    process:['Process Analysis','Анализ процессов','进程分析','Análisis de procesos','Prozessanalyse','Analyse des processus'],
    files:['File Analysis','Анализ файлов','文件分析','Análisis de archivos','Dateianalyse','Analyse des fichiers'],
    saved:['My profiles','Мои профили','我的配置方案','Mis perfiles','Meine Profile','Mes profils'],
    name:['Profile name','Название профиля','配置名称','Nombre del perfil','Profilname','Nom du profil'],
    save:['Save profile','Сохранить профиль','保存配置','Guardar perfil','Profil speichern','Enregistrer le profil'],
    savedOk:['Profile saved','Профиль сохранён','配置已保存','Perfil guardado','Profil gespeichert','Profil enregistré'],
    duplicate:['Name already in use','Название уже занято','名称已被使用','Nombre en uso','Name bereits vergeben','Nom déjà utilisé'],
    remove:['Delete profile','Удалить профиль','删除配置','Eliminar perfil','Profil löschen','Supprimer le profil'],
    removeQuestion:['Delete “{0}”?','Удалить «{0}»?','删除“{0}”吗？','¿Eliminar «{0}»?','„{0}“ löschen?','Supprimer « {0} » ?'],
    unavailable:['Check the OS and installed plugins','Проверьте ОС и установленные плагины','请检查操作系统和已安装插件','Comprueba el sistema y los complementos instalados','Betriebssystem und installierte Plugins prüfen','Vérifiez le système et les plugins installés'],
    mixed:['Pick plugins for one OS to save a profile.','Для сохранения профиля выберите плагины одной ОС.','保存配置时请选择同一系统的插件。','Selecciona complementos para un mismo sistema.','Wählen Sie für das Profil Plugins für ein Betriebssystem.','Sélectionnez les plugins d’un même système pour enregistrer le profil.'],
    dump:['Dump memory for all processes?','Сохранить память всех процессов?','导出所有进程的内存吗？','¿Volcar la memoria de todos los procesos?','Speicher aller Prozesse sichern?','Extraire la mémoire de tous les processus ?'],
    dumpAction:['Dump all processes','Сохранить все процессы','导出所有进程','Volcar todos los procesos','Alle Prozesse sichern','Extraire tous les processus'],
    up:['Move up','Выше','上移','Subir','Nach oben','Monter'],
    down:['Move down','Ниже','下移','Bajar','Nach unten','Descendre'],
    pending:['Cancel pending','Отменить ожидающие','取消等待中的任务','Cancelar pendientes','Wartende abbrechen','Annuler les tâches en attente'],
    all:['Cancel all','Отменить все','全部取消','Cancelar todo','Alle abbrechen','Tout annuler'],
    pendingConfirm:['Cancel pending runs across all cases ({0})? Running jobs will continue.','Отменить ожидающие запуски во всех кейсах ({0})? Начатые запуски продолжатся.','取消所有案件中等待的任务（{0}）？正在运行的任务会继续。','¿Cancelar las ejecuciones pendientes de todos los casos ({0})? Las activas continuarán.','Wartende Läufe aller Fälle abbrechen ({0})? Gestartete Läufe werden fortgesetzt.','Annuler les tâches en attente de tous les dossiers ({0}) ? Les tâches en cours continueront.'],
    allConfirm:['Cancel all active runs across all cases ({0}), including the current run?','Отменить все активные запуски во всех кейсах ({0}), включая текущий?','取消所有案件中的活动任务（{0}），包括当前任务？','¿Cancelar todas las ejecuciones de todos los casos ({0}), incluida la actual?','Alle aktiven Läufe aller Fälle abbrechen ({0}), einschließlich des aktuellen Laufs?','Annuler toutes les tâches actives de tous les dossiers ({0}), y compris celle en cours ?'],
    stop:['Confirm cancellation','Подтвердить отмену','确认取消','Confirmar cancelación','Abbruch bestätigen','Confirmer l’annulation'],
    back:['Go back','Назад','返回','Volver','Zurück','Retour'],
    failures:['Recent failures','Недавние ошибки','近期失败','Fallos recientes','Letzte Fehler','Échecs récents'],
    changed:['Queue changed. Check the new order.','Очередь изменилась. Проверьте новый порядок.','队列已更改，请检查新顺序。','La cola ha cambiado. Revisa el orden.','Warteschlange geändert. Prüfen Sie die Reihenfolge.','La file a changé. Vérifiez le nouvel ordre.'],
} satisfies Record<string,[string,string,string,string,string,string]>;

export const batchText = (key:keyof typeof labels,value:string|number='') =>
    labels[key][index[getLanguage()]].replace('{0}',()=>String(value));
