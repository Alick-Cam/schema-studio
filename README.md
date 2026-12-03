# Schema Studio

Schema Studio is a desktop editor for drawing database models. You can create entities (tables), add attributes (columns), connect entities with relationships, or start from a snapshot of a PostgreSQL database.

## Download for Windows

Download [SchemaStudio.exe](https://github.com/Alick-Cam/schema-studio/releases/latest/download/SchemaStudio.exe) from GitHub and double-click it to start. Python is not required to run the executable. To import a PostgreSQL schema, you also need the PostgreSQL client library as described below.

## Get started

To run from source:

1. Install Python 3.10 or later with Tkinter. Schema Studio's editor uses only the Python standard library.
2. On Windows, double-click `start_modeler.bat`. Alternatively, open a terminal in this folder and run:

   ```powershell
   python app.py
   ```

3. Click **Entity / table** in the left pane to add an entity, or drag it onto the canvas to place it. A new entity starts with an `id` primary-key attribute.
4. Select the entity and use the **Properties** pane on the right to change its name, schema, note, width, or height. Click **Apply details** to keep those changes. New and imported entities automatically use the minimum width needed for their name or widest attribute row; their width updates as you edit those details. Enter a width or drag the square handle at the entity's bottom-right corner to set it manually. Height cannot be reduced below the space needed for its attributes. Use **Add**, **Edit**, or **Remove** under **Attributes** to manage columns. Double-click an attribute to edit it.
5. Add another entity, then drag the small connector on one entity's header to the other to create a relationship. You can also click **Add relationship** and select the two entities. Select the line to set **One** or **Many** at each end in **Properties** (for 1:1, 1:N, or N:N relationships). A bar marks **One** and a fork marks **Many**. Drag a line to add a bend, then drag its round handles to reshape it. Double-click a line or right-click it to add another bend; right-click a handle to remove it.
6. Choose **File > Save** (or press Ctrl+S) to save your model. Choose **File > Open** (or press Ctrl+O) to reopen it later.

Drag entity cards to rearrange the diagram. Click **Auto Layout** beside **Fit** to arrange connected entities and add relationship bend points automatically. You can still move entities and bends afterward. When two relationship lines cross, a small curved bridge shows which line passes over the other. Scroll the mouse wheel over the canvas to zoom around the pointer. Drag empty canvas space to pan, or use the middle mouse button to pan from anywhere on the canvas. **Fit** and the zoom buttons also adjust the view. Ctrl+Z and Ctrl+Y undo and redo edits.

## Import a PostgreSQL schema

Choose **File > Import PostgreSQL** and enter the host, port, database, user, password, SSL mode, and optional schema names. Schema Studio imports tables and their columns, data types, nullability, defaults, primary keys, and foreign-key relationships. Save the resulting diagram with **File > Save**.

Import requires the PostgreSQL client library (`libpq.dll` on Windows). Install PostgreSQL client tools, or set `LIBPQ_PATH` to the library's full path if the app cannot find it. Import reads the database in a read-only transaction and closes the connection afterward. Model edits do not change the database, and the password is not saved in the model file.

Import creates a new diagram from a one-time snapshot. To refresh it, import again; Schema Studio does not merge the latest database state with edits in an existing model. Import covers ordinary and partitioned tables in non-system schemas. It does not import views, check constraints, or indexes other than primary keys.

## Model file format

Schema Studio saves models as UTF-8 JSON files with the `.schema.json` extension, for example `shop.schema.json`. The file contains the diagram title, entities and their attributes, positions, and sizes, relationships with their cardinality and bend points, and a `format_version` field (currently `1`). Use **File > Save as** to choose a different file name or location.

## Build and publish the Windows executable

On Windows, install the build dependency and run the build script:

```powershell
python -m pip install -r requirements-build.txt
./scripts/build_windows.ps1
```

The executable is created at `dist/SchemaStudio.exe`. The GitHub Actions release workflow runs the tests, builds this executable on Windows, and attaches it and the license to a GitHub Release when you push a version tag such as `v0.1.0`. Push the source and workflow to GitHub before pushing the tag.

## License

Schema Studio is currently free and open source under the [MIT License](LICENSE). You can also read the license in the app under **Help > License**. The copyright holder may choose different terms for future releases. Versions already distributed under MIT remain available under their MIT terms.
