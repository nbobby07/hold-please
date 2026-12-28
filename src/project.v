// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module tt_um_nbobby07_hold_please (
    input wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input wire ena, clk, rst_n
);
    // Bundled-data handshake. Host holds command and payload through ACK.
    reg [7:0] meta, host, pin_meta, pins;
    reg ack, busy, fault, marker, high_page;
    reg [15:0] staging, stretch, pause, watchdog;
    reg [15:0] code [0:63];
    reg [6:0] length, pc;
    reg [7:0] data, drive, drain, tx, rx, count;
    // The host fills TX before RUN and drains RX after HALT.
    reg [7:0] tx_buf [0:15];
    reg [7:0] rx_buf [0:15];
    reg [4:0] tx_len, tx_pos, rx_len, rx_pos;
    wire [4:0] unread = rx_len - rx_pos;
    wire [7:0] head = rx_buf[rx_pos[3:0]];

    wire request = host[7] != ack;
    wire [2:0] cmd = host[6:4];
    wire [15:0] ins = code[pc[5:0]];
    wire [2:0] pin_id = ins[10:8];
    wire stopping = request && cmd == 5;
    wire starting = request && cmd == 4 && !busy;
    wire [3:0] page = host[3:0];
    reg page_read;
    reg [3:0] page_result;
    wire [3:0] result = high_page ? rx[7:4] : rx[3:0];
    assign uo_out = {ack, busy, fault, marker, page_read ? page_result : result};
    assign uio_out = data & ~drain;
    assign uio_oe = drive & ~(data & drain) & {8{rst_n && ena && busy}};

    // Match the two stages of input synchronization, including the last
    // samples still in flight at HALT. Never stall the program for capture.
    reg [9:0] context_meta, context_sync;
    reg [3:0] trigger_mode;
    reg [16:0] previous;
    reg [22:0] elapsed;
    reg [39:0] events [0:31];
    reg [5:0] used;
    reg [5:0] cursor;
    reg overflow, expired;
    wire [16:0] snapshot = {context_sync[8:0], pins};
    wire trigger_hit = trigger_mode == 1 ||
                       (trigger_mode == 2 && snapshot[16]) ||
                       (trigger_mode[3] && pins[trigger_mode[2:0]] &&
                        !previous[{2'b00,trigger_mode[2:0]}]);
    wire [39:0] selected = cursor < used ? events[cursor[4:0]] : 40'b0;

    always @(posedge clk) begin
        if (!rst_n || !ena || starting) begin
            context_meta <= 0;
            context_sync <= 0;
            trigger_mode <= (rst_n && ena) ? page : 0;
            previous <= 0;
            elapsed <= 0;
            used <= 0;
            overflow <= 0;
            expired <= 0;
            cursor <= 0;
            page_read <= 0;
            page_result <= 0;
        end else begin
            context_meta <= {busy, marker, uio_oe};
            context_sync <= context_meta;
            previous <= snapshot;
            if (context_sync[9] && trigger_mode != 0 && !overflow && !expired) begin
                if (used != 0 || trigger_hit) begin
                    if (used == 0 || snapshot != previous) begin
                        if (used == 32) overflow <= 1;
                        else begin
                            events[used[4:0]] <= {snapshot[16], elapsed, snapshot[15:0]};
                            used <= used + 1'b1;
                        end
                    end
                    if (&elapsed) expired <= 1;
                    else elapsed <= elapsed + 1'b1;
                end
            end

            if (request && !busy && cmd == 7 && (page == 2 || page == 3)) begin
                page_read <= 1;
                page_result <= page[0] ? {3'b0, unread[4]} : unread[3:0];
            end else if (request && cmd == 6) begin
                page_read <= page >= 2;
                case (page)
                    2: begin
                        cursor <= 0;
                        page_result <= used[3:0];
                    end
                    3: page_result <= {expired, overflow, used[5:4]};
                    4,5,6,7,8,9,10,11,12,13: begin
                        page_result <= selected[(page-4)*4 +: 4];
                        if (page == 13 && cursor < used) cursor <= cursor + 1'b1;
                    end
                    14,15: page_result <= (!busy && unread != 0) ?
                                          (page[0] ? head[7:4] : head[3:0]) : 0;
                    default: page_result <= 0;
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n || !ena) begin
            meta <= 0;
            host <= 0;
            pin_meta <= 0;
            pins <= 0;
            ack <= 0;
            busy <= 0;
            fault <= 0;
            marker <= 0;
            high_page <= 0;
            staging <= 0;
            stretch <= 0;
            pause <= 0;
            watchdog <= 0;
            length <= 0;
            pc <= 0;
            data <= 0;
            drive <= 0;
            drain <= 0;
            tx <= 0;
            rx <= 0;
            tx_len <= 0;
            tx_pos <= 0;
            rx_len <= 0;
            rx_pos <= 0;
            count <= 0;
        end else begin
            meta <= ui_in;
            host <= meta;
            pin_meta <= uio_in;
            pins <= pin_meta;
            if (request) begin
                ack <= host[7];
                if (cmd == 6) high_page <= host[0];
                if (cmd == 5) busy <= 0;
                if (!busy) begin
                    case (cmd)
                        0: staging <= {staging[11:0], host[3:0]};
                        1: if (length < 64) begin
                            code[length[5:0]] <= staging;
                            length <= length + 1'b1;
                        end else fault <= 1;
                        2: begin
                            if (page != 1) length <= 0;
                            tx_len <= 0;
                            tx_pos <= 0;
                            rx_len <= 0;
                            rx_pos <= 0;
                            fault <= 0;
                        end
                        3: stretch <= staging;
                        4: begin
                            busy <= length != 0;
                            fault <= length == 0;
                            pc <= 0;
                            pause <= 0;
                            watchdog <= 0;
                            marker <= 0;
                            data <= 0;
                            drive <= 0;
                            count <= 0;
                            tx <= staging[7:0];
                            rx <= 0;
                            tx_pos <= 0;
                            rx_len <= 0;
                            rx_pos <= 0;
                        end
                        6: if (page == 15 && unread != 0) rx_pos <= rx_pos + 1'b1;
                        7: case (page)
                            0: drain <= staging[7:0];
                            1: if (tx_len < 16) begin
                                tx_buf[tx_len[3:0]] <= staging[7:0];
                                tx_len <= tx_len + 1'b1;
                            end else fault <= 1;
                            default: ;
                        endcase
                        default: ;
                    endcase
                end
            end

            if (busy && !stopping) begin
                if (pause != 0) pause <= pause - 1'b1;
                else if (pc >= length) begin
                    busy <= 0;
                    fault <= 1;
                end else begin
                    pc <= pc + 1'b1;
                    watchdog <= 0;
                    case (ins[15:12])
                        0: busy <= 0;
                        1: begin
                            drive[pin_id] <= 1;
                            data[pin_id] <= ins[0];
                        end
                        2: drive[pin_id] <= 0;
                        3: if (pins[pin_id] != ins[0]) begin
                            pc <= pc;
                            watchdog <= watchdog + 1'b1;
                            if (&watchdog) begin
                                busy <= 0;
                                fault <= 1;
                            end
                        end
                        4: pause <= {4'b0, ins[11:0]};
                        5: pause <= stretch;
                        6: begin
                            drive[pin_id] <= 1;
                            data[pin_id] <= ins[0] ? tx[0] : tx[7];
                            tx <= ins[0] ? tx >> 1 : tx << 1;
                        end
                        7: rx <= ins[0] ? {pins[pin_id], rx[7:1]} :
                                         {rx[6:0], pins[pin_id]};
                        8: tx <= ins[7:0];
                        9: count <= ins[7:0];
                        10: begin
                            count <= count - 1'b1;
                            if (count != 1) pc <= {1'b0, ins[5:0]};
                        end
                        11: if (tx != rx) pc <= {1'b0, ins[5:0]};
                        12: pc <= {1'b0, ins[5:0]};
                        13: marker <= ins[0];
                        14: begin
                            if (ins == 16'he000 && tx_pos < tx_len) begin
                                tx <= tx_buf[tx_pos[3:0]];
                                tx_pos <= tx_pos + 1'b1;
                            end else if (ins == 16'he100 && rx_len < 16) begin
                                rx_buf[rx_len[3:0]] <= rx;
                                rx_len <= rx_len + 1'b1;
                            end else if ((ins & 16'hffc0) == 16'he200) begin
                                if (tx_pos < tx_len) pc <= {1'b0, ins[5:0]};
                            end else begin
                                fault <= 1;
                                busy <= 0;
                            end
                        end
                        default: begin
                            fault <= 1;
                            busy <= 0;
                        end
                    endcase
                end
            end
        end
    end

`ifdef FORMAL
    always @* begin
        assert ((uio_oe & uio_out & drain) == 0);
        if (!rst_n || !ena || !busy) assert (uio_oe == 0);
    end
    always @(posedge clk)
        if (!$initstate && !$past(rst_n && ena)) begin
            assert (!busy && !fault && length == 0);
            assert (uio_oe == 0);
            assert (used == 0 && !page_read);
            assert (tx_len == 0 && rx_len == 0);
        end
    reg past_reset = 0;
    always @(posedge clk) begin
        if (!rst_n || !ena) past_reset <= 1;
        if (past_reset) begin
            assert (tx_pos <= tx_len && tx_len <= 16);
            assert (rx_pos <= rx_len && rx_len <= 16);
        end
    end
    always @(posedge clk)
        if (!$initstate && $past(used == 32 && rst_n && ena && !starting))
            assert (used == 32);
`endif
endmodule
`default_nettype wire
