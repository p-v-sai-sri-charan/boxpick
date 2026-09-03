const { contextBridge, ipcRenderer } = require('electron');

// The sidecar's base URL and auth token never reach this bridge at all --
// they stay inside the main process. The renderer only ever gets JSON
// results back through ipcRenderer.invoke, per the plan's contextBridge
// isolation design.
contextBridge.exposeInMainWorld('api', {
  health: () => ipcRenderer.invoke('sidecar:health'),
  systemInfo: () => ipcRenderer.invoke('sidecar:systemInfo'),
  diagnostics: () => ipcRenderer.invoke('sidecar:diagnostics'),
  resetLibrary: (opts) => ipcRenderer.invoke('sidecar:resetLibrary', opts),
  getProfile: () => ipcRenderer.invoke('sidecar:getProfile'),
  setProfile: (profile) => ipcRenderer.invoke('sidecar:setProfile', profile),
  licenseStatus: () => ipcRenderer.invoke('sidecar:licenseStatus'),
  licenseActivate: (email) => ipcRenderer.invoke('sidecar:licenseActivate', email),
  licensePricing: (provider) => ipcRenderer.invoke('sidecar:licensePricing', provider),
  licenseCheckout: (email, plan, provider) =>
    ipcRenderer.invoke('sidecar:licenseCheckout', email, plan, provider),
  search: (query, limit, filters) => ipcRenderer.invoke('sidecar:search', query, limit, filters),
  places: () => ipcRenderer.invoke('sidecar:places'),
  placePhotos: (placeName) => ipcRenderer.invoke('sidecar:placePhotos', placeName),
  listMoods: () => ipcRenderer.invoke('sidecar:listMoods'),
  moodPhotos: (mood) => ipcRenderer.invoke('sidecar:moodPhotos', mood),
  listDocuments: () => ipcRenderer.invoke('sidecar:listDocuments'),
  onThisDay: () => ipcRenderer.invoke('sidecar:onThisDay'),
  listDuplicates: () => ipcRenderer.invoke('sidecar:listDuplicates'),
  listPeople: () => ipcRenderer.invoke('sidecar:listPeople'),
  personPhotos: (personId) => ipcRenderer.invoke('sidecar:personPhotos', personId),
  renamePerson: (personId, name) => ipcRenderer.invoke('sidecar:renamePerson', personId, name),
  deletePerson: (personId) => ipcRenderer.invoke('sidecar:deletePerson', personId),
  mergePeople: (targetId, sourceIds) => ipcRenderer.invoke('sidecar:mergePeople', targetId, sourceIds),
  listCollections: (kind) => ipcRenderer.invoke('sidecar:listCollections', kind),
  createCollection: (kind, name) => ipcRenderer.invoke('sidecar:createCollection', kind, name),
  deleteCollection: (collectionId) => ipcRenderer.invoke('sidecar:deleteCollection', collectionId),
  collectionPhotos: (collectionId) => ipcRenderer.invoke('sidecar:collectionPhotos', collectionId),
  addToCollection: (collectionId, photoIds) => ipcRenderer.invoke('sidecar:addToCollection', collectionId, photoIds),
  removeFromCollection: (collectionId, photoIds) =>
    ipcRenderer.invoke('sidecar:removeFromCollection', collectionId, photoIds),

  indexStart: (folders) => ipcRenderer.invoke('sidecar:indexStart', folders),
  jobsStatus: () => ipcRenderer.invoke('sidecar:jobsStatus'),
  jobsPause: () => ipcRenderer.invoke('sidecar:jobsPause'),
  jobsResume: () => ipcRenderer.invoke('sidecar:jobsResume'),
  listFolders: () => ipcRenderer.invoke('sidecar:listFolders'),
  removeFolder: (folderId) => ipcRenderer.invoke('sidecar:removeFolder', folderId),
  setProviderMode: (mode) => ipcRenderer.invoke('sidecar:setProviderMode', mode),
  pickFolder: () => ipcRenderer.invoke('dialog:pickFolder'),
  showInFolder: (filePath) => ipcRenderer.invoke('shell:showInFolder', filePath),
  trashAndDeletePhoto: (photoId, filePath) => ipcRenderer.invoke('shell:trashAndDeletePhoto', photoId, filePath),
  trashPhotos: (items) => ipcRenderer.invoke('shell:trashPhotos', items),
  restorePhoto: (photoId, filePath) => ipcRenderer.invoke('shell:restorePhoto', photoId, filePath),
  openRecycleBin: () => ipcRenderer.invoke('shell:openRecycleBin'),
  sharePhotos: (filePaths) => ipcRenderer.invoke('shell:sharePhotos', filePaths),
  shareApp: () => ipcRenderer.invoke('shell:shareApp'),
  openLogsFolder: () => ipcRenderer.invoke('shell:openLogsFolder'),
  basicDiagnostics: () => ipcRenderer.invoke('app:basicDiagnostics'),
  sendDiagnosticReport: (reportText) => ipcRenderer.invoke('shell:sendDiagnosticReport', reportText),
  quitApp: () => ipcRenderer.invoke('app:quit'),

  onSidecarStatus: (callback) => {
    ipcRenderer.on('sidecar:starting', () => callback('starting'));
    ipcRenderer.on('sidecar:ready', () => callback('ready'));
    ipcRenderer.on('sidecar:error', (_event, message) => callback('error', message));
  },
  onModelsProgress: (callback) => {
    ipcRenderer.on('models:progress', (_event, p) => callback(p));
  },
  onUpdateReady: (callback) => {
    ipcRenderer.on('app:updateReady', (_event, info) => callback(info));
  },
});
