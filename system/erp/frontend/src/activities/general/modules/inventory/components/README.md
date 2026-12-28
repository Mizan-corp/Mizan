# Components

Parts used only by this module's screens (and by purchases, which depends on inventory); shared parts
belong in the shared kit (`@/components`).

- `InventoryHeader`: the title and the inventory tabs.
- `ProductPicker`: search a product (server-side) and pick it.
- `ProductDetail`: a product's card (stock per branch, barcodes, picture, movement log, purchase prices).
- `LabelsDialog`: printing barcode labels of one product or a selection, and a barcode for those with none.
- `ProductPicture`: the product form's picture field and the one upload call (the picture the website card shows).
