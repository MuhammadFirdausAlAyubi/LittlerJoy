
document.addEventListener("DOMContentLoaded", function () {
    const quantityInput = document.getElementById("jumlah-produk");
    const minusButton = document.getElementById("kurangi-jumlah");
    const plusButton = document.getElementById("tambah-jumlah");
    const checkoutQuantity = document.getElementById("jumlah-checkout");

    if (!quantityInput) return;

    function syncQuantity() {
        let quantity = parseInt(quantityInput.value, 10);

        if (Number.isNaN(quantity)) quantity = 1;

        quantity = Math.max(1, Math.min(99, quantity));
        quantityInput.value = quantity;

        if (checkoutQuantity) {
            checkoutQuantity.value = quantity;
        }
    }

    if (minusButton) {
        minusButton.addEventListener("click", function () {
            syncQuantity();
            quantityInput.value = Number(quantityInput.value) - 1;
            syncQuantity();
        });
    }

    if (plusButton) {
        plusButton.addEventListener("click", function () {
            syncQuantity();
            quantityInput.value = Number(quantityInput.value) + 1;
            syncQuantity();
        });
    }

    quantityInput.addEventListener("input", syncQuantity);
    quantityInput.addEventListener("change", syncQuantity);

    syncQuantity();
});
