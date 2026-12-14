from .design import W, C, put, label, GLOBAL, PROJECT, PAGES


class Actions:
    def refresh(self, initial=False):
        self.epoch += 1

        def loaded(rows):
            self.data = {"projects": [dict(x, kind="project") for x in rows]}
            self.ready = True
            if initial:
                self.restore()
                self.load_layout()
            self.error("")
            self.draw()

        self.request(["project", "list"], loaded)

    def run_action(self, name, item=None):
        if name == "Refresh":
            return self.refresh()
        if name == "Resume":
            return self.open_project(self.pid, True)
        self.error("Not implemented · " + name)

    def open_item(self, x):
        if x.get("kind") == "project":
            self.open_project(x["id"])
        else:
            self.inspect(x)

    def full_detail(self, x):
        w = W.QDialog(self)
        w.resize(660, 480)
        layout = W.QVBoxLayout(w)
        v = W.QPlainTextEdit()
        v.setReadOnly(True)
        v.setPlainText("\n\n".join(f"{k}    {v}" for k, v in x.items()))
        put(layout, self.title(x["name"]), v, self.btn("Close", w.accept))
        w.exec()

    def item_actions(self, layout, x):
        if x.get("kind") == "project":
            put(layout, self.btn("Open project", lambda: self.open_item(x), "primary"))

    def palette(self):
        w = W.QDialog(self)
        w.setWindowTitle(self.trn("Search / commands"))
        w.resize(560, 460)
        layout = W.QVBoxLayout(w)
        q = W.QLineEdit()
        lst = W.QListWidget()
        put(layout, q, lst)
        q.setPlaceholderText(self.trn("Search / commands"))
        choices = [
            (
                self.trn(n) + "   ·   " + self.trn("Global Workspace"),
                lambda n=n: self.go(n),
            )
            for n in GLOBAL
        ]
        if self.pid:
            choices.extend(
                (
                    self.trn(n) + "   ·   " + self.project()["name"],
                    lambda n=n: self.go(n),
                )
                for n in PROJECT
            )
        choices.extend(
            (self.trn(n) + "   ·   Action", lambda n=n: self.run_action(n))
            for n in dict.fromkeys(PAGES["Home"][1] + PAGES[self.route][1])
        )
        for k in ["projects", "tasks", "knowledge", "assets"]:
            for x in self.data.get(k, []):
                choices.append(
                    (
                        x["name"]
                        + "    ·    "
                        + k
                        + "    "
                        + self.project(x.get("project_id")).get("name", ""),
                        lambda x=x: self.open_item(x),
                    )
                )

        def update(txt):
            lst.clear()
            for i, (n, fn) in enumerate(choices):
                if txt.casefold() in n.casefold():
                    it = W.QListWidgetItem(n)
                    it.setData(C.Qt.UserRole, i)
                    lst.addItem(it)
            lst.setCurrentRow(0)

        q.textChanged.connect(update)
        update("")
        lst.itemActivated.connect(w.accept)
        q.returnPressed.connect(w.accept)
        old = q.keyPressEvent

        def key(e):
            if e.key() in (C.Qt.Key_Down, C.Qt.Key_Up):
                lst.setCurrentRow(
                    max(
                        0,
                        min(
                            lst.count() - 1,
                            lst.currentRow() + (1 if e.key() == C.Qt.Key_Down else -1),
                        ),
                    )
                )
            else:
                old(e)

        q.keyPressEvent = key
        if w.exec() and lst.currentItem():
            choices[lst.currentItem().data(C.Qt.UserRole)][1]()

    def setup_tools(self):
        self.tabs = W.QTabWidget()
        for k in ["Terminal", "Logs", "Output", "Sessions"]:
            self.tabs.addTab(label("—", "muted"), k)
        self.tabs.setCornerWidget(self.btn("×", self.toggle_tools, "flat"))
        put(self.tools, self.tabs)

    def close_tools(self):
        return True
