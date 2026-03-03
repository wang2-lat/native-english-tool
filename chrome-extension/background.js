// Background service worker — context menu setup

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: 'analyze-selection',
    title: 'Analyze with Native English Tool',
    contexts: ['selection'],
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === 'analyze-selection' && tab.id) {
    chrome.tabs.sendMessage(tab.id, {
      action: 'analyze-selection',
      text: info.selectionText,
    });
  }
});
