import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AppLink } from "../app/components/AppLink";
import { routerMock } from "./setup";

describe("AppLink", () => {
  it("dựng thẻ a thật để mở tab mới và trình đọc màn hình hoạt động", () => {
    render(<AppLink href="/theo-doi">Tra cứu</AppLink>);

    const link = screen.getByRole("link", { name: "Tra cứu" });
    expect(link).toHaveAttribute("href", "/theo-doi");
  });

  it("điều hướng bằng router thay vì tải lại cả trang", async () => {
    const user = userEvent.setup();
    render(<AppLink href="/khieu-nai">Gửi khiếu nại</AppLink>);

    await user.click(screen.getByRole("link", { name: "Gửi khiếu nại" }));

    expect(routerMock.push).toHaveBeenCalledWith("/khieu-nai");
  });

  it("nhường lại cho trình duyệt khi người dùng giữ Cmd hoặc Ctrl", () => {
    render(<AppLink href="/khieu-nai">Gửi khiếu nại</AppLink>);

    const link = screen.getByRole("link", { name: "Gửi khiếu nại" });
    // Chặn điều hướng thật ở document sau khi AppLink đã xử lý sự kiện. JSDOM
    // không triển khai navigation, nhưng điều này vẫn kiểm được AppLink không
    // gọi router khi người dùng giữ phím bổ trợ.
    document.addEventListener("click", (event) => event.preventDefault(), { once: true });
    fireEvent.click(link, { metaKey: true });

    expect(routerMock.push).not.toHaveBeenCalled();
  });

  it("vẫn gọi onClick mà nơi dùng truyền vào", async () => {
    const onClick = vi.fn();
    const user = userEvent.setup();
    render(
      <AppLink href="/" onClick={onClick}>
        Trang chủ
      </AppLink>,
    );

    await user.click(screen.getByRole("link", { name: "Trang chủ" }));

    expect(onClick).toHaveBeenCalledTimes(1);
    expect(routerMock.push).toHaveBeenCalledWith("/");
  });

  it("tôn trọng onClick đã chặn sự kiện", async () => {
    const user = userEvent.setup();
    render(
      <AppLink href="/" onClick={(event) => event.preventDefault()}>
        Trang chủ
      </AppLink>,
    );

    await user.click(screen.getByRole("link", { name: "Trang chủ" }));

    expect(routerMock.push).not.toHaveBeenCalled();
  });

  it("giữ nguyên các thuộc tính khác như className", () => {
    render(
      <AppLink href="/" className="button button-primary">
        Trang chủ
      </AppLink>,
    );

    expect(screen.getByRole("link", { name: "Trang chủ" })).toHaveClass("button", "button-primary");
  });
});
