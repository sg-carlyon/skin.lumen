"""Lumen: open a folder (e.g. POV's Movies or TV shows menu) with its FIRST item selected.

Kodi remembers the last item picked in each folder, so a menu reopened from the home would otherwise land on
whatever was chosen last time (e.g. Trending) instead of Search.
Usage: RunScript(special://skin/extras/scripts/open_list.py,<folder path>)
"""
import sys
import xbmc

path = sys.argv[1] if len(sys.argv) > 1 else ''
if path:
    xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % path)
    key = path.split('action=')[-1] if 'action=' in path else path
    monitor = xbmc.Monitor()
    for _ in range(150):  # up to 15 s for the add-on to list the folder
        if monitor.waitForAbort(0.1):
            break
        if (xbmc.getCondVisibility('Window.IsActive(videos) + !Container.IsUpdating')
                and key in xbmc.getInfoLabel('Container.FolderPath')
                and int(xbmc.getInfoLabel('Container.NumItems') or 0) > 0):
            if xbmc.getInfoLabel('Container.CurrentItem') != '1':
                xbmc.executebuiltin('SetFocus(%s,0,absolute)' % xbmc.getInfoLabel('System.CurrentControlID'))
            break
