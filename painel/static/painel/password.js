document.addEventListener("DOMContentLoaded", () => {

    const fields = document.querySelectorAll(
        'input[type="password"]'
    );

    fields.forEach((field) => {

        const wrapper = document.createElement("div");
        wrapper.className = "password-field";

        field.parentNode.insertBefore(wrapper, field);
        wrapper.appendChild(field);

        const button = document.createElement("button");

        button.type = "button";
        button.className = "password-toggle";
        button.textContent = "Mostrar";

        const label = field.labels?.[0]?.textContent
            .trim().replace(/:$/, "") || "senha";

        button.setAttribute(
            "aria-label", `Mostrar ${label}`
        );

        if (field.id) {
            button.setAttribute("aria-controls", field.id);
        }

        wrapper.appendChild(button);

        button.addEventListener("click", () => {

            const isHidden = field.type === "password";

            field.type = isHidden ? "text" : "password";

            button.textContent = isHidden
                ? "Ocultar"
                : "Mostrar";

            button.setAttribute(
                "aria-label",
                `${button.textContent} ${label}`
            );

        });

    });

});